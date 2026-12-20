<!-- A diagnostic reading of the published script study and its reproduction plan. -->
# Timing a fixed Playwright script across six browser hosts

[View results](https://browserwars.ai/#script) · [CSV](../../data/measurements.csv) · [Definitions](../../data/studies.json)

All six hosts passed all six rounds of WebArena task 344 on December 20, 2026. The runner issued the same Playwright steps over CDP without a model. Each timing below is a median in milliseconds across matched successful rounds.

| Host | Handover | First page | Steps | Round trip | Estimated USD per run |
| --- | ---: | ---: | ---: | ---: | ---: |
| Anchor Browser | 1,463.5 | 3,690 | 1,878.5 | 23 | 0.010833 partial |
| Browser Use | 502.5 | 3,446 | 1,830.5 | 22 | 0.001000 partial |
| Browserbase | 500.5 | 5,508 | 2,223.5 | 35 | 0.000307 |
| Kernel | 755.5 | 4,942.5 | 2,026.5 | 33 | 0.001133 |
| Oya | 1,398 | 6,022.5 | 2,232.5 | 37.5 | 0.000315 |
| Steel | 1,288 | 4,542 | 2,365 | 34 | 0.000278 |

## Finding a bottleneck

Handover ends when Playwright connects. First page includes sign-in, the dashboard load and a common half-second pause. The subsequent steps wait on elements. Browserbase had the shortest handover. Browser Use had the shortest first page, steps and round trip. Oya had the longest first page and round trip. Adding column medians would give a misleading total because each can come from a different round.

The runner was a Google Cloud VM in us-central1, the region Oya’s cloud runs in. The other hosts’ regions are unverified. Builds were unmatched, so the table cannot identify a cause.

Billing increments and session charges can change cost ordering. Partial estimates exclude some charges. The [supplement](../../data/supplements.json) preserves earlier interrupted observations separately.

## Preview the protocol

From the repository root, run this offline plan with [uv installed](../../bench/hosts/README.md). It creates no browser sessions.

```sh
make bench ARGS="--study script --rounds 6"
```

Oya Browser publishes BrowserWars and participates in the comparison. See [all eight studies](../../README.md#choose-a-study) and the [methodology](../../bench/hosts/METHOD.md).
