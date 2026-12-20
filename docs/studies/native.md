<!-- A diagnostic reading of the published native study and its reproduction plan. -->
# How many successful tasks can an agent repeat without a navigation model?

[View results](https://browserwars.ai/#native) · [CSV](../../data/measurements.csv) · [Definitions](../../data/studies.json)

Oya solved 14 of 20 tasks on its first attempt in a rerun on December 20, 2026. Browser Use and Browserbase each solved 11 of 20 on December 16. Replaying the successful tasks in fresh sessions widened the gap. The two sides were measured four days apart, so read the comparison with that in mind.

| Agent | First run | Successful paired replays |
| --- | ---: | ---: |
| Browser Use | 11/20 | 0/11 |
| Browserbase | 11/20 | 1/11 |
| Oya (December 20, v1.0.398) | 14/20 | 13/14 |
| Anchor Browser | 9/20 | No paired replays |

## What counts as a replay

The denominator is every first-run pass. The saved workflow has to reach the answer without a model navigating the browser and the answer has to pass the WebArena Verified grader. Gemini still reads the final answer. An application that prohibits all model calls would need a different extraction step.

For Oya, 13 passes represent 93% of first-run successes and 65% of the original tasks. Use the first figure to estimate repeatability after success and the second to understand workload coverage.

The December 16, 2026 run allowed 120 seconds per task. Oya was run again by itself on December 20, 2026 on v1.0.398, with the same tasks, time limit and grader, after a release changed how it saves and replays playbooks. Its December 16 results were 10/20 first runs and 6/10 replays. The other hosts were not run again. Anchor ran the same tasks on December 18 without saving workflows. Its separate task 344 experiment cannot fill those nine gaps. Kernel and Steel had no comparable native workflow in this study. One attempt per task and unverified regions limit generalization.

## Preview the protocol

From the repository root, run this offline plan with [uv installed](../../bench/hosts/README.md). It creates no browser sessions.

```sh
make bench ARGS="--study native --rounds 1 --tasks 0 5 11 41 62 77 107 108 119 127 131 183 196 208 209 217 288 291 344 345"
```

Oya Browser publishes BrowserWars and participates in the comparison. See [all eight studies](../../README.md#choose-a-study) and the [methodology](../../bench/hosts/METHOD.md).
