# Does response delay change the first-page render gap?

November 21, 2026 · PDF Rendering Lab 001

Yes, in this setup, and in the opposite direction from the original hypothesis. With range loading enabled, the linearized PDF rendered page one about 405–414 ms later than the nonlinearized PDF at 0 ms of configured header delay, versus 80–105 ms later at 100 ms. The difference narrowed in all eight matched blocks from the two accepted pairs. With ranges disabled, the paired gaps stayed between 5 and 22 ms.

## Accepted comparisons

The gaps below are medians of within-block linearized minus nonlinearized timings. The last column is the median of the block-level changes when moving from 0 to 100 ms. All times are milliseconds.

| Pair | Ranges | Gap at 0 ms | Gap at 100 ms | Change with added delay |
| --- | --- | ---: | ---: | ---: |
| 3 | Enabled | +414.00 | +80.35 | −333.65 |
| 4 | Enabled | +404.90 | +104.60 | −297.05 |
| 3 | Disabled | +5.05 | +9.65 | +2.90 |
| 4 | Disabled | +7.40 | +21.85 | +20.75 |

The median of the two paired delay effects with ranges enabled was −315.35 ms. Pair 3 ran 100 ms first and pair 4 ran 0 ms first. The earlier accepted 100 ms run fell in an incomplete pair and contributes no block to this comparison.

### Median first-page render time

Each cell summarizes eight measured trials across the two accepted pairs. These condition medians describe absolute time and are not the inputs to the paired gap calculation.

| PDF structure | Ranges | 0 ms header delay | 100 ms header delay |
| --- | --- | ---: | ---: |
| Nonlinearized | Enabled | 776.55 ms | 1,016.70 ms |
| Linearized | Enabled | 1,181.45 ms | 1,104.40 ms |
| Nonlinearized | Disabled | 859.90 ms | 951.95 ms |
| Linearized | Disabled | 869.00 ms | 963.40 ms |

### What the request traces show

In every range-enabled trial in the accepted pairs, the nonlinearized PDF started three range requests before render at both delays. The linearized PDF started four at 100 ms and five at 0 ms. The extra pre-render request at 0 ms covered bytes 32,768–49,151.

At 0 ms, Chromium reported a median 126,101 PDF body bytes before render for the linearized file and 80,185 for the nonlinearized file. At 100 ms those medians were 105,621 and 93,497 bytes. The body budget was shared across the initial response and the range responses. These observations show that removing the delay changed request activity and how many transfer bytes were observed before render. The experiment did not isolate the timing contribution of any one request.

## Attempt record

Both dry runs passed the known-range browser observer and before/after delivery calibrations with zero PDF trials. The missed-slot auditor fix also passed the regression tests and validated the original zero-invocation ledger. The earlier campaign’s frozen evidence remains available at its original revision.

| Pair | 0 ms header delay | 100 ms header delay |
| --- | --- | --- |
| 1 | Rejected at the observer probe. The clock interval was 5.211 ms. | Accepted. All 32 trials passed. |
| 2 | Rejected on trial 17. A server write was 94.218 ms late. | Rejected on trial 31. The clock interval was 5.097 ms. |
| 3 | Accepted. All 32 trials passed. | Accepted. All 32 trials passed. |
| 4 | Accepted. All 32 trials passed. | Accepted. All 32 trials passed. |

Five of eight runs passed, forming two complete pairs. All eight runs were attempted once. The engine was PDF.js 5.6.205 in Chromium 151.0.7922.34, with Playwright 1.62.1, Node 24.22.3 and qpdf 12.4.2.
## Method

- Use the original pair of 100-page PDFs. Run all four combinations of PDF structure and PDF.js range loading at 0 ms and 100 ms of configured response-header delay.
- Hold the shared body budget at 125,000 bytes/s with 2,048-byte pacing quanta. Keep the browser, viewer, PDF.js settings, worker, canvas, and timing endpoint fixed within the round.
- Run four pairs in the fixed order 0/100, 100/0, 100/0, 0/100. A run schedules 16 warmup and 16 measured trials, with each condition in every block. The plan allows 256 total trials, including 128 warmups. Retain rejections and stop after the eight attempts.
- Accept a run after the pre/post delivery controls, complete schedule, corpus and pixel checks, network accounting, 5 ms clock-boundary gate, and independent audit pass. The maximum allowed late server write is 25 ms. Require two accepted pairs for a delay comparison.
- Compute linearized minus nonlinearized first-page render time within each block. Compare the matching block differences across delays in each accepted pair, then report pair estimates. Request starts and CDP body bytes observed before render are secondary. CDP body bytes can include overlapping byte ranges.

## Reproduce

Use the source revision and plan hash in [the machine-readable results](data/round-two.json). Set up the original corpus and pinned Chromium using the [setup guide](first-page-local.md). The benchmark runs locally and uses the Node executable supplied at admission.

```sh
pnpm --filter @pdf-benchmark/runner build

for delay in 0 100; do
  node packages/runner/dist/controlled-delivery.js \
    --round-two-delay "$delay" --calibrate-only \
    --output-dir "results/raw/round-two/dry-run/delay-$delay" || exit
done

.venv/bin/python -B packages/runner/scripts/run_round_two.py \
  --node "$(command -v node)" \
  --dry-run-dir results/raw/round-two/dry-run \
  --output-dir results/raw/round-two/measurement
```

Use fresh output directories. The JSON records every attempt, hashes of the raw reports, and independently audited rows for accepted runs. First-page time ends when the PDF.js canvas render promise resolves. The response-header delays are application-level controls. The timings describe this PDF pair, renderer, and workstation.
