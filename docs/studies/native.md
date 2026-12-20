<!-- A diagnostic reading of the published native study and its reproduction plan. -->
# How many successful tasks can an agent repeat without a navigation model?

[View results](https://browserwars.ai/#native) · [CSV](../../data/measurements.csv) · [Definitions](../../data/studies.json)

All six hosts ran the same 20 tasks in one run on December 20, 2026. Oya solved 12 on its first attempt. Anchor Browser, Browser Use and Browserbase each solved 9. Replaying the successful tasks in fresh sessions widened the gap.

| Agent | First run | Successful paired replays |
| --- | ---: | ---: |
| Anchor Browser | 9/20 | No paired replays |
| Browser Use | 9/20 | 0/9 |
| Browserbase | 9/20 | 6/9 |
| Oya | 12/20 | 11/12 |

## What counts as a replay

The denominator is every first-run pass. The saved workflow has to reach the answer without a model navigating the browser and the answer has to pass the WebArena Verified grader. Gemini still reads the final answer. An application that prohibits all model calls would need a different extraction step.

For Oya, 11 passes represent 92% of first-run successes and 55% of the original tasks. Use the first figure to estimate repeatability after success and the second to understand workload coverage.

The run allowed 120 seconds per task. Six of Oya’s eight first-run misses and nine of Browser Use’s eleven were timeouts. Anchor ran the same tasks in the same run without saving workflows. Its separate task 344 experiment cannot fill those nine gaps. Kernel and Steel had no comparable native workflow in this study. The runner was a Google Cloud VM in us-central1, the region Oya’s cloud runs in. The other hosts’ regions are unverified. One attempt per task limits generalization: a difference of three tasks may be chance.

## Preview the protocol

From the repository root, run this offline plan with [uv installed](../../bench/hosts/README.md). It creates no browser sessions.

```sh
make bench ARGS="--study native --rounds 1 --tasks 0 5 11 41 62 77 107 108 119 127 131 183 196 208 209 217 288 291 344 345"
```

Oya Browser publishes BrowserWars and participates in the comparison. See [all eight studies](../../README.md#choose-a-study) and the [methodology](../../bench/hosts/METHOD.md).
