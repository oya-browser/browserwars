<!-- A diagnostic reading of the published script study and its reproduction plan. -->
# Timing a fixed Playwright script across six browser hosts

[View results](https://browserwars.ai/#script) · [CSV](../../data/measurements.csv) · [Definitions](../../data/studies.json)

All six hosts passed all six rounds of WebArena task 344 on December 16, 2026. The runner issued the same Playwright steps over CDP without a model. Each timing below is a median in milliseconds across matched successful rounds.

| Host | Handover | First page | Steps | Round trip | Estimated USD per run |
| --- | ---: | ---: | ---: | ---: | ---: |
| Anchor Browser | 1,573.5 | 4,606.5 | 2,080.5 | 23.5 | 0.010833 partial |
| Browser Use | 612.5 | 3,608 | 2,132 | 23 | 0.001000 partial |
| Browserbase | 929.5 | 6,305.5 | 2,792 | 72.5 | 0.000408 |
| Kernel | 803 | 5,101.5 | 2,063.5 | 32.5 | 0.001200 |
| Oya | 1,724 | 6,434 | 3,247 | 73.5 | 0.000415 |
| Steel | 1,410.5 | 4,890.5 | 2,489.5 | 37 | 0.000278 |

## Finding a bottleneck

Handover ends when Playwright connects. First page includes sign-in, the dashboard load and a common half-second pause. The subsequent steps wait on elements. Browser Use had the shortest handover and first page. Kernel completed the steps fastest. Adding column medians would give a misleading total because each can come from a different round.

Oya used six warm starts. Its higher round-trip time warrants testing the connection path separately. Regions and builds were unmatched, so the table cannot identify a cause.

Billing increments and session charges can change cost ordering. Partial estimates exclude some charges. The [supplement](../../data/supplements.json) preserves earlier interrupted observations separately.

## Preview the protocol

From the repository root, run this offline plan with [uv installed](../../bench/hosts/README.md). It creates no browser sessions.

```sh
make bench ARGS="--study script --rounds 6"
```

Oya Browser publishes BrowserWars and participates in the comparison. See [all eight studies](../../README.md#choose-a-study) and the [methodology](../../bench/hosts/METHOD.md).
