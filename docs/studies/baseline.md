<!-- A diagnostic reading of the published baseline study and its reproduction plan. -->
# Why startup and completion need separate clocks

[View results](https://browserwars.ai/#baseline) · [CSV](../../data/measurements.csv) · [Definitions](../../data/studies.json)

Every host passed WebArena task 41 on December 20, 2026. The shared agent received 2,240 input tokens on each host. If the application starts a session for every request, its user waits through two distinct phases.

| Host | Startup through sign-in (ms) | Observation through final answer (ms) |
| --- | ---: | ---: |
| Anchor Browser | 4,934 | 2,839 |
| Browser Use | 3,789 | 2,120 |
| Browserbase | 5,502 | 3,064 |
| Kernel | 6,541 | 1,885 |
| Oya | 7,029 | 3,996 |
| Steel | 5,520 | 3,664 |

## Which clock matters to a caller?

Browser Use reached the first observation 2,752 ms sooner than Kernel. Kernel then completed the task 235 ms sooner. Adding those two measured intervals for each individual attempt gives 5,909 ms for Browser Use and 8,426 ms for Kernel. A caller measuring only completion would miss the startup gap. Oya was the slowest on both clocks.

The completion interval includes model work and stops before grading. Output lengths varied from 317 to 677 tokens. Attributing those timings to the browser transport alone would require separate measurements. The [fixed script](script.md) removes model generation from the comparison.

There was one attempt per host. The runner was a Google Cloud VM in us-central1, the region Oya’s cloud runs in. The other hosts’ regions are unverified. Builds and starting states varied. These timings describe the observed task only.

## Preview the protocol

From the repository root, run this offline plan with [uv installed](../../bench/hosts/README.md). It creates no browser sessions.

```sh
make bench ARGS="--study baseline --tasks 41 --rounds 1"
```

Oya Browser publishes BrowserWars and participates in the comparison. See [all eight studies](../../README.md#choose-a-study) and the [methodology](../../bench/hosts/METHOD.md).
