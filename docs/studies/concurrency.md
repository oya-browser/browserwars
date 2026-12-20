<!-- A diagnostic reading of the published concurrency study and its reproduction plan. -->
# What two simultaneous browser starts tell us about capacity

[View results](https://browserwars.ai/#concurrency) · [CSV](../../data/measurements.csv) · [Definitions](../../data/studies.json)

All six hosts brought two browsers to readiness on December 16, 2026. The runner started both requests together and held the first session open until the second attempt finished. Each session had to load the controlled fixture.

| Host | Ready | Time until both were ready (ms) |
| --- | ---: | ---: |
| Anchor Browser | 2/2 | 1,737 |
| Browser Use | 2/2 | 912 |
| Browserbase | 2/2 | 1,754 |
| Kernel | 2/2 | 1,400 |
| Oya (December 20, v1.0.398) | 2/2 | 3,156 |
| Steel | 2/2 | 1,859 |

## Why the time column is unranked

Readiness counts tie. Elapsed time reflects when the slower of the two starts finished. The accounts had undisclosed tiers and each host ran just once. Oya’s row is from a rerun of Oya alone on December 20, 2026 on v1.0.398. The other hosts were not run again. On December 16 it took 6,214 ms, with one warm start and one Daytona start.

Two successes demonstrate that both sessions could coexist under the tested conditions. Extrapolating to ten or a thousand browsers would require controlled account limits, a larger workload and separate evidence for failures and queuing.

The command previews one host. To plan a comparison, select each provider separately and supply its actual public plan label when available.

## Preview the protocol

From the repository root, run this offline plan with [uv installed](../../bench/hosts/README.md). It creates no browser sessions.

```sh
make bench ARGS="--study concurrency --providers oya --plan-label Undisclosed"
```

Oya Browser publishes BrowserWars and participates in the comparison. See [all eight studies](../../README.md#choose-a-study) and the [methodology](../../bench/hosts/METHOD.md).
