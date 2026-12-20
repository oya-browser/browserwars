<!-- The full diagnostic and the separate interrupted observations use distinct denominators. -->
## Same script on six browser hosts, December 15, 2026

> Historical engineering notes from Oya Browser. See the [current studies](../../README.md#choose-a-study) for the published comparisons.

BrowserWars is built by Oya Browser, one of the hosts tested. The author founded Oya.

All six hosts passed all six rounds of the same Playwright script on WebArena task 344. No model was used. Each figure is a median across those six rounds.

| Host | Passed | Handover (ms) | First page (ms) | Script (ms) | Round trip (ms) | Estimated USD/run |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Anchor Browser | 6/6 | 1,436 | 3,920 | 1,928 | 23 | $0.010833 partial |
| Browser Use | 6/6 | 604 | 3,632 | 2,237.5 | 23 | $0.001000 partial |
| Browserbase | 6/6 | 923.5 | 6,827 | 3,034 | 73.5 | $0.000437 |
| Kernel | 6/6 | 912.5 | 6,596 | 2,454.5 | 32 | $0.001467 |
| Oya | 6/6 | 4,857 | 10,202 | 6,325.5 | 204 | $0.000773 |
| Steel | 6/6 | 1,431.5 | 10,057.5 | 3,404.5 | 35.5 | $0.000486 |

The browser builds differed. Regions were unverified, and the initial page states did not all match. Partial estimates exclude bandwidth. Anchor’s estimate includes its $0.01 session fee.

The evidence is in `bench/hosts/runs/20261215T190922250161Z/summary.json`.

The runner changed after these measurements to stop on native playbook deletion errors. The private evidence archive keeps the original verifier for all three six-host runs. From `bench/hosts`, use the code hash from the corresponding plan in place of `HASH` and its run directory in place of `RUN`.

```sh
.venv/bin/python runs/.revisions/HASH/run.py --verify runs/RUN
```

### Oya startup and command latency

Oya’s 4,857 ms median handover includes fresh persona creation (368.5 ms median), the SDK start call including readiness polling (3,493.5 ms) and the CDP connection (1,006 ms). Medians of the parts need not sum to the overall median. The earlier 4,521 ms observation covered four shared rounds in a different run.

Investigate time to browser readiness and the 204 ms command round trip first. The latter includes network distance, so repeat from a verified common region before attributing the difference to the browser. Removing one metadata lookup from native generation affects a different study. These results do not measure that change.

### Interrupted schedules, excluded from the table above

The first schedule (`20261215T154043032167Z`) ended after 24 of 36 attempts. All four completed rounds passed. The site displays its medians separately, recomputed from the attempt journal with `script.report`.

We ran the same Playwright script on WebArena task 344 without a model. The run stopped after 30 of 36 planned attempts when the dashboard menu failed to become ready on Kernel in round five. Round six never started. Pass counts include all attempts. Timing and cost medians use the four rounds in which every host passed.

| Host | Passed | Handover (ms) | First page (ms) | Script (ms) | Round trip (ms) | Estimated USD/run |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Anchor Browser | 5/5 | 1,662 | 4,534.5 | 2,079.5 | 25 | $0.010833 partial |
| Browser Use | 5/5 | 561 | 3,867 | 1,930.5 | 23 | $0.001000 partial |
| Browserbase | 5/5 | 925 | 6,856.5 | 3,032 | 74.5 | $0.000433 |
| Kernel | 4/5 | 857.5 | 12,271 | 2,867 | 32.5 | $0.002200 |
| Oya | 5/5 | 4,521 | 10,572.5 | 4,443.5 | 149.5 | $0.000721 |
| Steel | 5/5 | 1,900.5 | 10,098 | 3,698.5 | 39.5 | $0.000486 |

These observations are diagnostic. The schedule was incomplete, browser builds differed, and provider regions and starting conditions were unmatched or unverified. Separate infrastructure tests also ran during the early rounds. Partial estimates exclude bandwidth. Anchor’s estimate includes a $0.01 session fee. An earlier interrupted run is excluded.

BrowserWars is built by Oya Browser, one of the hosts tested. The author founded Oya.

Source: `bench/hosts/runs/20261215T170233393763Z/summary.json`.
