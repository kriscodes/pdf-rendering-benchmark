"""Run the fixed PDF response-header-delay comparison after a passed dry run."""

import argparse
import json
import subprocess
from pathlib import Path
from statistics import median

from summarize_controlled_delivery import ROOT, audit_report, calibration_audit, require, sha256

PLAN = ROOT / "experiments/round-two.json"
RUNNER = ROOT / "packages/runner/dist/controlled-delivery.js"
PURPOSE = "controlled-delivery-calibration-only"


def verify_dry_run(directory, plan):
    evidence = []
    for delay in (0, 100):
        path = directory / f"delay-{delay}" / "report.json"
        report = json.loads(path.read_text())
        experiment = report["experiment"]
        require(report["status"] == "passed" and report["purpose"] == PURPOSE and report["trials"] == [],
                f"Dry run at {delay} ms must pass without measuring PDF trials")
        require(experiment["id"] == plan["id"] and experiment["delivery"]["responseHeaderDelayMs"] == delay,
                f"Dry run at {delay} ms used the wrong profile")
        require(report["sourceHashes"]["experiments/round-two.json"] == sha256(PLAN),
                "Dry run used a different plan")
        for filename, digest in report["sourceHashes"].items():
            require(digest == sha256(ROOT / filename), f"Source changed since dry run: {filename}")
        require(report["observerProbe"]["status"] == "passed", "Dry-run browser observer did not pass")
        require([stage["stage"] for stage in report["deliveryCalibrations"]] == ["before", "after"],
                "Dry run lacked before/after calibrations")
        for stage in report["deliveryCalibrations"]:
            calibration_audit(stage, experiment)
        evidence.append({"delayMs": delay, "reportSha256": sha256(path), "pdfTrials": 0})
    return evidence


def run_profile(node, output, delay, plan):
    report_path = output / "report.json"
    with output.with_suffix(".log").open("x") as log:
        completed = subprocess.run([str(node), str(RUNNER), "--round-two-delay", str(delay),
                                    "--output-dir", str(output)], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    result = {"delayMs": delay, "exitCode": completed.returncode, "directory": output.name}
    if not report_path.exists():
        return {**result, "status": "rejected", "reason": "Runner did not retain a report", "attemptedTrials": 0}
    report = json.loads(report_path.read_text())
    result.update(reportSha256=sha256(report_path), attemptedTrials=len(report["trials"]),
                  plannedTrials=4 * (plan["warmupBlocks"] + plan["measuredBlocks"]))
    if completed.returncode or report["status"] != "passed":
        reason = report.get("error") or (report.get("cleanupErrors") or ["Runner failed"])[0]
        return {**result, "status": "rejected", "reason": reason.splitlines()[0]}
    try:
        audited = audit_report(report_path, round_two_delay=delay)
    except (OSError, ValueError, TypeError, KeyError, IndexError) as error:
        return {**result, "status": "rejected", "reason": str(error)}
    return {**result, "status": "accepted", "browser": {
                name: report["environment"][name] for name in ("node", "chromium", "pdfjs", "playwright", "qpdf")
            }, "summary": audited["summary"], "trials": audited["trials"]}


def analyze_pairs(pairs, minimum_accepted):
    comparisons = []
    for pair in pairs:
        runs = pair["runs"]
        if len(runs) != 2 or any(run["status"] != "accepted" for run in runs):
            continue
        low, high = sorted(runs, key=lambda run: run["delayMs"])
        comparison = {"pair": pair["pair"]}
        for metric, get_contrast in {
            "rangeEnabled": lambda run: run["summary"]["pairedStructureEffect"]["rangeEnabled"],
            "rangeDisabled": lambda run: run["summary"]["pairedStructureEffect"]["rangeDisabled"],
            "rangeInteraction": lambda run: run["summary"]["differenceOfStructureEffects"],
        }.items():
            low_contrast, high_contrast = get_contrast(low), get_contrast(high)
            differences = [right["differenceMs"] - left["differenceMs"]
                           for left, right in zip(low_contrast["blocks"], high_contrast["blocks"], strict=True)]
            comparison[metric] = {"at0Ms": low_contrast["medianMs"], "at100Ms": high_contrast["medianMs"],
                                  "delayEffectMedianMs": median(differences), "delayEffectByBlockMs": differences}
        comparisons.append(comparison)
    result = {"status": "comparison-supported" if len(comparisons) >= minimum_accepted else "insufficient-accepted-pairs",
              "acceptedPairs": len(comparisons), "pairs": comparisons}
    if len(comparisons) >= minimum_accepted:
        result["medianOfPairEffectsMs"] = {metric: median(pair[metric]["delayEffectMedianMs"] for pair in comparisons)
                                           for metric in ("rangeEnabled", "rangeDisabled", "rangeInteraction")}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node", type=Path, required=True)
    parser.add_argument("--dry-run-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    plan = json.loads(PLAN.read_text())
    require(plan["schemaVersion"] == 1 and plan["pairs"] == [[0, 100], [100, 0], [100, 0], [0, 100]]
            and plan["minimumAcceptedPairs"] == 2
            and (plan["warmupBlocks"], plan["measuredBlocks"]) == (4, 4), "Unexpected fixed round two schedule")
    dry_run = verify_dry_run(args.dry_run_dir, plan)
    require(not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip(),
            "Commit the experiment before measuring")
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    node = args.node.resolve(strict=True)
    inputs = {"nodeVersion": subprocess.check_output([node, "--version"], text=True).strip(),
              "nodeSha256": sha256(node), "planSha256": sha256(PLAN), "sourceCommit": source}
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {"schemaVersion": 1, "state": "running", "plan": plan, "inputs": inputs, "dryRun": dry_run, "pairs": []}

    def save():
        pending = output / "summary.tmp"
        pending.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
        pending.replace(output / "summary.json")

    save()
    for ordinal, delays in enumerate(plan["pairs"], 1):
        pair = {"pair": ordinal, "plannedOrder": delays, "runs": []}
        report["pairs"].append(pair)
        for delay in delays:
            require(sha256(node) == inputs["nodeSha256"] and sha256(PLAN) == inputs["planSha256"],
                    "The runtime or experiment plan changed after admission")
            run = run_profile(node, output / f"pair-{ordinal}-delay-{delay}", delay, plan)
            pair["runs"].append(run)
            save()
            print(f"Pair {ordinal}, {delay} ms: {run['status']} ({run['attemptedTrials']} attempted trials)"
                  + (f" — {run['reason']}" if "reason" in run else ""), flush=True)
    report["comparison"] = analyze_pairs(report["pairs"], plan["minimumAcceptedPairs"])
    report["state"] = "complete"
    save()
    print(f"Round two evidence: {output / 'summary.json'}", flush=True)


if __name__ == "__main__":
    main()
