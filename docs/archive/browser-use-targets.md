<!-- Engineering targets from the recorded studies. Keep local diagnostics separate from provider results. -->
# Oya performance targets against Browser Use

> Historical engineering notes from Oya Browser. See the [current studies](../../README.md#choose-a-study) for the published comparisons.

These targets use the December 15, 2026 [recorded study results](../../frontend/app/results/). For latency, aim below the Browser Use value while holding correctness, isolation and cleanup constant. A perfect pass count is a ceiling. Match it and compare speed on the same successful work. The measurements below are historical observations. Browser builds and starting states differed, and provider regions were unverified.

## Time gaps

| Study and metric | Oya | Browser Use | Reduction needed to tie |
| --- | ---: | ---: | ---: |
| Same script, handover | 4,857 ms | 604 ms | 4,253 ms |
| Same script, first page | 10,202 ms | 3,632 ms | 6,570 ms |
| Same script, execution | 6,325.5 ms | 2,237.5 ms | 4,088 ms |
| Same script, command round trip | 204 ms | 23 ms | 181 ms |
| Shared agent, startup | 23,160 ms | 4,476 ms | 18,684 ms |
| Two fresh sessions ready | 5,303 ms | 910 ms | 4,393 ms |
| Upload, 64 KiB | 1,688 ms | 236 ms | 1,452 ms |
| Download, 64 KiB | 982 ms | 163 ms | 819 ms |
| Response after 60 seconds idle | 110 ms | 24 ms | 86 ms |

Both providers passed six of six same-script attempts. Each infrastructure check and the shared-agent task had one observation per provider. Repeating those checks under matched conditions is necessary to confirm a lead.

## Reliability, cost and agent performance

| Metric | Oya | Browser Use | Goal |
| --- | ---: | ---: | --- |
| Form, frame, shadow DOM | 3/3 | 3/3 | Keep all three |
| Cookie and local storage restoration | 2/2 | 2/2 | Keep both on fresh sessions |
| Transfer integrity | 2/2 | 2/2 | Keep both directions intact |
| Survived idle | Yes | Yes | Stay responsive |
| Concurrent sessions ready | 2/2 | 2/2 | Keep both ready |
| Same-script billed time | 27.8125 s | 60 s | Track separately from performance |
| Same-script estimated cost per run | $0.000773 | $0.001000 partial | Compare complete invoices before claiming savings |
| Shared-agent task passed | 1/1 | 1/1 | Keep passing |
| Shared-agent completion | 4,117 ms | 4,637 ms | Stay below 4,637 ms |
| Shared-agent input + output tokens | 2,240 + 364 | 2,240 + 727 | Stay below 2,967 total tokens |
| Workflow reuse, saved | 2/4 | 2/4 | At least 3/4 |
| Workflow reuse, completed replays | 2 | 1 | Keep completions and increase graded passes |
| Workflow reuse, passed attempts | 7/9 | 9/10 | Improve pass rate and reduce skips |
| Workflow reuse, failed / skipped | 2 / 3 | 1 / 2 | Aim for zero of both |
| Workflow reuse, matched pairs | 0/4 | 1/4 | At least 2/4 |
| Workflow reuse, matched speedup | Unmeasured | 1.786× on one pair | Establish valid pairs before comparing |
| Native first passes | 12/20 | 10/20 | Keep at least 12 and reduce seven timeouts |
| Native first time on successes | 43,212 ms | 81,987 ms | Compare times on common successes |
| Native first input + output tokens | 60,562 + 205 | 80,132 + 8,664 | Track token use on common successes |
| Native replay passes | 9/20 | 0/20 | Improve on nine with no model fallback |
| Native replay time / model calls | 19,329 ms / 0 | No successful replay | Reduce time and maintain zero calls |

Native agents and shared-agent workflow reuse are different studies. A replay that executes without a valid matched task result cannot establish a speedup. The [local PostgreSQL experiments](local-oya-postgres.md) measure code changes using borrowed workers. Local attachment and first-page timings cannot replace fresh cloud-session results in these tables.

## First-page investigation on local PostgreSQL 16

The Docker fixture reported control service availability after 4.32 seconds while the image initializer remained active until 20.76 seconds. That initializer flushes Magento's cache. The [hosted deployment](../../infra/webarena/k8s/stack.yaml) already checks for initializer exit. The local runner now requires a successful exit, then verifies the service and signs in with a separate preflight client. Browser login, dashboard checks, the fixed pause and task grading are unchanged.

| Local measurement | Original median | Corrected median | Original slowest | Corrected slowest |
| --- | ---: | ---: | ---: | ---: |
| Docker setup and preflight | 20,265.5 ms | 38,883 ms | 23,841 ms | 40,323 ms |
| First synthetic login fetch | 10,329.5 ms | 263.5 ms | 11,455 ms | 329 ms |
| Deliver first response to browser | 6 ms | 6 ms | 8 ms | 6 ms |
| Attached browser through dashboard | 13,045.5 ms | 2,627 ms | 13,892 ms | 2,930 ms |
| **Fixture start through dashboard** | **33,494.5 ms** | **41,588.5 ms** | **37,613 ms** | **43,309 ms** |
| Script | 1,131 ms | 1,201.5 ms | 1,324 ms | 1,369 ms |
| Command round trip | 4 ms | 4 ms | 5 ms | 5 ms |

All six task 344 attempts in each version passed the official grader and released their resources. The total sums each attempt's setup, handover and dashboard time before taking the median. Both versions used the same running local Oya worker, a fresh WebArena container per trial, seed 42 and the same timing wrapper. One earlier diagnostic attempt failed because the wrapper passed an extra argument to the route handler. It reported a cleanup error and is excluded from both schedules. The wrapper was corrected before the baseline.

The corrected dashboard time is below Browser Use's recorded 3,632 ms cloud observation. **This does not establish a win.** A different fixture and a local worker make the two timings unsuitable for ranking. Total local wait increased by 8,094 ms, and the script median rose by 70.5 ms. This is a setup correction. Oya code did not change in this comparison. The two historical relay failures have no confirmed cause.

Private evidence in `bench/hosts/runs/` includes original `20261215T230940221728Z`, corrected `20261215T231644696603Z`, and the diagnostic wrapper failure `20261215T230844198406Z`. The per-attempt phase measurements are in `oya-local-page-20261215/timings.json`. A separate trace (`20261215T232305699733Z`) timed the Playwright calls inside two more passing attempts. Opening Marketing took 92 and 79 ms. Clicking All Reviews took 972 and 948 ms, about 80% of the script time. Reading the count took 149 and 161 ms. The longest fixture fetches during the second click lasted 455 and 421 ms. These overlapping timings do not isolate Oya's contribution. The next Oya-specific investigation should separate waiting for the submenu to become actionable from command execution and document loading.

The final retry fix restored the read-only service check within the existing reset deadline. A separate run without the diagnostic wrapper (`20261215T232510791263Z`) passed in 2,541 ms from attachment to dashboard and 1,157 ms for the script. It is excluded from both six-round schedules. The earlier schedules remain verifiable using their archived runner revisions.
