<!-- A diagnostic reading of the published baseline study and its reproduction plan. -->
# Why startup and completion need separate clocks

[View results](https://browserwars.ai/#baseline) · [CSV](../../data/measurements.csv) · [Definitions](../../data/studies.json)

Every host passed WebArena task 41 on December 16, 2026. The shared agent received 2,240 input tokens on each host. If the application starts a session for every request, its user waits through two distinct phases.

| Host | Startup through sign-in (ms) | Observation through final answer (ms) |
| --- | ---: | ---: |
| Anchor Browser | 5,978 | 3,140 |
| Browser Use | 4,203 | 5,277 |
| Browserbase | 7,236 | 4,408 |
| Kernel | 6,148 | 3,204 |
| Oya | 8,460 | 2,513 |
| Steel | 6,232 | 3,662 |

## Which clock matters to a caller?

Browser Use reached the first observation 4,257 ms sooner than Oya. Oya then completed the task 2,764 ms sooner. Adding those two measured intervals for each individual attempt gives 9,480 ms for Browser Use and 10,973 ms for Oya. A caller measuring only completion would miss the startup gap.

The completion interval includes model work and stops before grading. Output lengths varied from 307 to 554 tokens. Attributing those timings to the browser transport alone would require separate measurements. The [fixed script](script.md) removes model generation from the comparison.

There was one attempt per host. Regions were unverified and builds and starting states varied. These timings describe the observed task only.

## Preview the protocol

From the repository root, run this offline plan with [uv installed](../../bench/hosts/README.md). It creates no browser sessions.

```sh
make bench ARGS="--study baseline --tasks 41 --rounds 1"
```

Oya Browser publishes BrowserWars and participates in the comparison. See [all eight studies](../../README.md#choose-a-study) and the [methodology](../../bench/hosts/METHOD.md).
