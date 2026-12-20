<!-- Method reference for researchers: what the benchmark measures, its controls, its four studies and its limits. -->
# Benchmark method

This guide describes what the BrowserWars benchmark measures, what it holds constant, how each study is run, and what its results can and cannot establish. Read it before you interpret or publish a result. To run the benchmark, see [Getting started](README.md#getting-started).

**Topics**

- [What the benchmark measures](#what-the-benchmark-measures)
- [Task selection](#task-selection)
- [Controls](#controls)
- [Studies](#studies)
- [Metrics](#metrics)
- [Reading a report](#reading-a-report)
- [Evidence and verification](#evidence-and-verification)
- [Estimated cloud cost](#estimated-cloud-cost)
- [Limitations](#limitations)

## What the benchmark measures

The benchmark compares Oya Browser, Browser Use Cloud, Browserbase, Steel, Kernel and Anchor Browser as **remote browser hosts**. Each official SDK provisions a fresh session. One Playwright client controls Chromium over CDP and sends the same task instructions and the same observation format to Gemini. This isolates hosting differences as far as the [controls](#controls) allow.

The baseline and reuse studies do **not** measure the following:

- The vendors' own agent policies.
- Oya's native context compression.
- Stealth or CAPTCHA solving.

The [native replay study](#native-replay-study) is the one place where each vendor's own agent runs. The [same-script study](#same-script-study) is the one place where no model runs at all. Each study is reported separately and never combined with another.

## Task selection

Tasks come from the dataset bundled with [WebArena Verified](https://servicenow.github.io/webarena-verified/) 1.2.3.

| Scope | Tasks |
| --- | --- |
| WebArena Verified 1.2.3, all sites | 812 |
| shopping_admin, the Magento admin site that the benchmark uses | 182 |
| Eligible for this benchmark | 86 |

A task is eligible when all of the following are true:

- It uses only the shopping_admin site and starts at the admin dashboard.
- It retrieves an answer and does not create, change or delete data.
- It has exactly one evaluator, the official `AgentResponseEvaluator`, which grades the final answer.

Tasks that write data, span other sites, or need a full network-event evaluator are excluded.

> **Important**
> A result from this benchmark is a **subset score**. It cannot be compared with full-suite WebArena scores.

**To choose tasks**

| Selection | Option | Tasks |
| --- | --- | --- |
| Pilot (default) | none | Task 41 for the baseline study; task 344 for the reuse and native replay studies |
| Expanded | `--expanded` | 41 reads the dashboard, 344 opens reviews, 345 filters reviews by month, 209 searches customers |
| Your own list | `--tasks 41 344 …` | Any eligible IDs from `--list` |
| Full read-only suite | `--all` | All 86 eligible tasks |

One task is a pilot. For a research report, decide on the tasks and the seed in advance, and publish every attempt.

### Running the full read-only suite

```sh
make bench ARGS="--all --rounds 1 --run"
```

> **Important**
> The full suite is large. One round with six providers is 516 billable browser sessions and up to 15,480 Gemini calls. Trials run one at a time, and the shared site is reset before each one, which takes up to 3 minutes. Plan for more than a day of wall-clock time per round on the hosted site. To shorten a run, select fewer providers or [run your own copy of the site](SETUP.md#running-your-own-copy-in-docker).

Print the plan first, without `--run`, to see the exact session count for your selection.

## Controls

Every attempt in a round uses the same values for the following:

| Control | Value |
| --- | --- |
| Task prompt | Built from the task intent, the answer schema and common rules. The expected answer is never shown to the model. |
| Model | One `GEMINI_MODEL` and one key for every provider, temperature zero, JSON response mode, at most 2,048 generated tokens per call |
| Viewport | 1280 × 900, device scale factor 1 |
| Locale and time zone | `en-US`; UTC unless `BENCH_TIMEZONE` is set for every participant |
| Observation | Playwright's accessibility snapshot of the page body, with URL lines removed and Magento key segments masked, capped at 32,000 characters |
| Budget | 30 model calls and 120 seconds of solving time per task |
| Site state | Reset to the same synthetic data before every attempt |
| Proxy | None. See the note that follows. |
| Order | A seeded order that rotates within each task. With a number of rounds that is a multiple of the provider count, every provider holds every position equally often. |

The default of five rounds is not a multiple of six providers, so in a default run one provider never goes first in a task; pass `--rounds 6` or a multiple of it for a balanced order.

Trials run one at a time. Model responses, and therefore later pages, can still differ between attempts.

> **Note**
> Every host runs without a proxy. Steel, Browser Use and Anchor Browser take that as a session option. Anchor Browser records and traces sessions and blocks ads by default, so its adapter turns all three off. Oya's cloud browsers otherwise send page traffic through a residential exit, so each Oya session runs on a temporary identity created with `proxy: { direct: true }` and removed afterwards. Results recorded before this change (Oya SDK 0.3.0 and earlier pins) included that proxy in Oya's startup and task times.

## Studies

The four studies answer different questions. Their results are never pooled.

### Baseline study

**Question.** With the same agent on every host, which host starts faster, finishes faster and passes more often?

Each attempt starts a fresh session, signs in, and lets the shared Gemini agent solve the task. The default plan is task 41, six providers, five rounds and seed 42, which is up to **30 cloud sessions and 900 generation calls**.

```sh
make bench ARGS="--tasks 41 --rounds 5 --seed 42 --run"
```

The baseline study needs at least two providers.

### Reuse study

**Question.** When the same task is repeated, how much time does a saved sequence of actions save on each host?

`--study reuse` accepts one or more hosts and defaults to task 344. One expanded round allows up to 72 sessions. It requires `make bench-extras`.

Each block has three arms:

1. **First.** Gemini navigates with read-only actions and signals when the answer is visible. An independent Gemini call reads the current page, and the official grader must pass before anything is saved. A successful recording contains control handles and actions. No answer, sign-in state or model history is reused.
2. **Fresh.** A new signed-in session solves the task again from a new prompt.
3. **Optimized.** A new signed-in session replays the saved actions through the host's own mechanism.

The seed determines whether the fresh or the optimized arm goes first. Both end with the same live extraction request. A missing recording skips only the replay. A released browser that could not load the dashboard ends that block. An uncertain release stops the study.

The optimized arm runs a different mechanism on each host:

| Host | What the optimized arm runs |
| --- | --- |
| [Oya](https://oyabrowser.com/docs/playbooks) | The runner imports a temporary version-1 playbook from the successful Gemini actions, then calls the SDK's `play()` once on the controller's own Playwright page with healing turned off. The SDK fetches the playbook's generated Playwright code and runs it over the same CDP connection that the other hosts use. The runner verifies the step count and the fallback flag, then removes the playbook. |
| [Browser Use](https://github.com/browser-use/workflow-use/tree/8b72e5e328a9b752212261434dcb065db7ca80ec) | The runner validates a workflow-use definition and dispatches its deterministic actions through `WorkflowController` on the prepared cloud page. The runner handles the required final extraction. No managed agent and no AI repair. |
| [Browserbase](https://docs.stagehand.dev/v3/best-practices/caching) | Stagehand 3.7.5 local `ActCache`. The runner seeds the SDK cache with the successful sequence under the task and the canonical dashboard URL, using pinned internal methods. A cache hit requires a successful SDK replay. No server cache, no Stagehand model inference and no self-healing. |
| [Steel](https://steel.dev/docs/control/commands) | A Playwright script that the runner owns, run over CDP, as Steel recommends for repeated scripts. |
| [Kernel](https://www.kernel.sh/about) | The runner sends validated steps to a fixed Playwright script that runs inside the browser VM through the SDK. |
| [Anchor Browser](https://docs.anchorbrowser.io/quickstart/create-session) | A Playwright script that the runner owns, run over CDP, the same one as Steel. |

Oya requires SDK 0.3.0 or later. The SDK checks a SHA-256 digest of the page's current URL before the first step. With healing turned off, a broken step fails the attempt in the controller's process: nothing is retried, and nothing about it is sent to Oya's server.

A pair counts only when all three arms pass with the same initial observation hash, the same model version and the same Chromium build, with complete usage, successful cleanup, and confirmed action reuse without model fallback.

> **Note**
> In this study the runner, not the vendor, produces what is replayed. Steel, Kernel and Anchor Browser have no verified native prompt cache here. Script completion, cache hits and playbook replays are separate mechanisms. Session recordings, profiles and cookies are never treated as action reuse. These measurements describe the adapters in this repository. They do not rank the vendors' own agents.

### Native replay study

**Question.** Of the tasks each agent passed on the first run, how many passed again in a fresh session with zero model calls during navigation?

`--study native` defaults to task 344. Install `make bench-extras` for Browser Use and Browserbase. The runner requests the same Gemini model and uses the same task and site for each vendor. Anchor runs navigation on its own account. The runner keeps the Gemini key for the shared answer extraction.

Each block has a first run and a conditional replay.

1. **First run.** The vendor's agent works on the prepared page. The official grader scores the answer independently of whether the agent can save a workflow.
2. **Second run.** When a first run passes and the vendor saves a workflow, its runner replays that workflow in a fresh, signed-in session.

On both runs, the same Gemini reader extracts the final answer after navigation. The official evaluator grades it. The reader is included in elapsed time and excluded from the navigation call and token counts. This study does not measure end-to-end model-free execution.

| Host | What the first run saves | How the second run replays it |
| --- | --- | --- |
| Oya | The agent run, saved with `to_playbook` as generated Playwright code | `play()` runs that code on the controller's page |
| Browser Use | A workflow definition, written by workflow-use's `generate_workflow_from_prompt` | workflow-use's `Workflow.run`, with agent fallback turned off |
| Browserbase | Stagehand 3.7.5's local agent cache | The same instruction must hit that cache |
| Steel | Not offered: Steel exports an agent trace only | No replay |
| Kernel | Not offered: Kernel runs Playwright that the customer supplies | No replay |
| Anchor Browser | [Perform Web Task](https://docs.anchorbrowser.io/agentic-browser-control/ai-task-completion) runs on the prepared page and returns no saved workflow | Replay unmeasured |

The report prints one row per host and task:

| Column | Meaning |
| --- | --- |
| `mechanism` | The vendor's saved artifact or first-run tool |
| `1st run`, `1st time`, `1st tokens` | Result, elapsed time, and the vendor agent's own model tokens (input+output) |
| `2nd run`, `2nd time`, `2nd tokens` | The same three values for the replay |
| `2nd model calls` | The number of model calls made during replay navigation |

**Rules**

- Divide qualifying N+1 passes by all first-run passes for that host. A failed first run affects only the first-run score.
- Match each first run to its one replay slot by host, task and round. The prompts must match. A separate run of the same task cannot fill that slot.
- Credit a replay only if the workflow was saved, replay completed, the grader accepted the answer and the measured navigation model-call count was exactly zero. Missing counts cannot certify a pass.
- In a paired study, a first-run pass that yielded no workflow still counts in the denominator. A host with no first-run passes or only a first-run study has no replay rate or rank.
- Rank by the unrounded percentage. Each host can pass a different set of tasks on its first run. Times, tokens and costs stay unranked.
- If browser or workflow cleanup fails, the merge rejects the run even when the task was interrupted.

**How the runner checks model use**

- Oya disables healing, checks for fallback and counts requests to model endpoints during playback.
- Browser Use disables agent fallback and replaces the model with a counter that stops playback on a call.
- Browserbase Stagehand reports a cache hit and token usage. The runner infers zero calls only on a hit with explicit zero input and output tokens.

**Allowances that apply to every host**

- Magento's page URLs carry a per-session secret, so Stagehand's cache key uses the fixed dashboard address.
- A workflow-use workflow must end with a read step. The Browser Use agent is asked to use its extract action, and the replay leaves that closing step out because the shared extraction reads the answer.
- The Browser Use replay starts on the prepared, signed-in page, because a saved workflow has no opening navigation.

**Not tested**

- Browser Use Cloud's rerunnable scripts, because they cannot be pointed at the shared model.
- The Steel and Kernel rows describe the vendor documentation read on 2026-12-13. They start no session and carry no figures. Their runner-owned Playwright script stays in the reuse study.
- The 20-task Anchor sample used Perform Web Task alone. It saved no workflows and attempted no replays. A separate pilot tested Automation Tasks.

**Checking a separate Anchor sample**

From `bench/hosts`, run `.venv/bin/python anchor_evidence.py runs/ORIGINAL runs/ANCHOR` with the two dated folders. The exporter checks the journals, task IDs, prompt hashes, settings, model reports and cleanup before printing an aggregate. A 120-second timeout counts as a miss. A cancelled request may return no navigation model information. Keep the original study and this supplement separate. Never copy raw responses or private session records to the site.

The December 18 sample used three Anchor evidence folders. Browser creation failed before task 288. A second request, for task 291, returned HTTP 402. Neither reached the agent. The continuation covered only the four tasks the agent had never seen, in their original order. No completed attempt was repeated.

To reproduce this aggregate, append the billing rejection and continuation folders to the command, in that order. Omitting the continuation gives the unranked prefix. The exporter rejects a partial continuation, any overlapping attempt or a startup failure that reached a browser. The original 20-task study keeps its own evidence and model counts.

**Anchor Automation Tasks pilot**

On December 18, 2026, Anchor's agent counted the shop's reviews in two new first runs of read-only task 344. Both used the same prepared hosted WebArena page, prompt and 120-second solve limit as the native study. Action Index and human intervention were disabled. The shared reader extracted each answer independently for the official grader. No action script or human supplied the demonstration.

| Workflow source | First run | Generation and checks | Replay in a new session |
| --- | --- | --- | --- |
| [Finished session](https://docs.anchorbrowser.io/api-reference/tasks/generate-a-task) | Passed in 24.456 s | Failed after 61.576 s | Not attempted |
| [Recorded demonstration](https://docs.anchorbrowser.io/advanced/demonstrations-api) | Passed in 28.722 s | Ready in 29.966 s | Passed in 15.676 s |

For the demonstration the runner submitted the captured actions only after the first grade passed. Generation time adds submission to polling and configuration time, excluding fixture release and setup. Solve times include shared answer extraction and exclude browser setup. The runner checked the task's ownership, disabled [AI fallback](https://docs.anchorbrowser.io/advanced/self-healing#turning-ai-fallback-off), and replayed the pinned version once on a fresh signed-in session.

The workflow contained zero planned AI segments. The [session](https://docs.anchorbrowser.io/api-reference/browser-sessions/get-browser-session) reported zero agent steps. The [run status](https://docs.anchorbrowser.io/api-reference/tasks/get-task-run-status) supplied no navigation model-call count. The replay passed the grader, but these counters cannot establish zero navigation model calls. Neither pilot changes the 9/20 first-run score or supplies a ranked replay.

In `bench/hosts`, run `.venv/bin/python anchor_pilot.py` for an offline plan. Adding `--run` starts the billable finished-session trial. Adding both `--demonstration` and `--run` selects the billable recording trial instead. Each invocation allows one first run, workflow generation and at most one replay. Use only the synthetic hosted fixture. The runner requests removal of its own generated task after either outcome. Check cleanup before starting another trial if interrupted.

Use `.venv/bin/python anchor_pilot.py --export runs/RUN` offline for each dated folder listed in the report. Only the two validated summaries belong in `frontend/app/results/anchor-automation.json`. Keep raw journals, provider identifiers, browser data and generated code private.

### Same-script study

**Question.** With no model involved, how long does each host take to hand over a browser, load the first page and run the same Playwright script, and what does that run cost?

`--study script` accepts one or more hosts and runs task 344 only. The default plan is six providers, five rounds and seed 42, which is up to **30 cloud sessions and 0 Gemini calls**. It needs no Gemini key.

```sh
make bench ARGS="--study script --run"
```

Each attempt starts a fresh session and signs in. The runner's own Playwright client then runs one checked-in script over CDP. The script opens the Marketing menu, opens All Reviews and reads the review count with a fixed locator. The official evaluator grades what it read. The script lives in `script.py` and is covered by the plan's code hash.

The report prints one row per host, in the order given:

| Column | Meaning |
| --- | --- |
| `passed` | Attempts that the official grader accepted, out of all attempts |
| `handed over` | The SDK's create request through the runner's CDP connection |
| `first page` | The CDP connection through the signed-in dashboard |
| `script` | The checked-in steps, from the first step through the value read |
| `round trip` | The median of 20 no-op `page.evaluate` calls on the idle dashboard |
| `cost per run`, `billed` | Estimated USD at public rates, and the browser time after the host's rounding |

**Rules**

- Every host runs the same script from the runner, including Kernel. Nothing runs inside a vendor's VM.
- Each step waits for the next element. The timed script contains no fixed pauses.
- A pass means that the grader accepted the answer, not that the script finished. A step that cannot act is a counted failure, and the study goes on.
- Medians use only rounds in which every host passed. A browser that did not start is shown and is not timed, and it stops the study, as in the baseline study.
- `handed over` plus `first page` equals `startup_ms`.
- The private attempt journal stores each completed no-op duration in `roundtrip_samples_ms`, in order. Only a complete sequence produces `roundtrip_ms`. The runner rounds the median once, then uses those round medians for the report. A connection time (`cdp_ms`) is a separate measurement. If the runner receives cancellation after collecting samples, it attempts to save them after cleanup in `pending.json`. These rows remain unscored. Abrupt process termination can still lose samples.
- The local Oya handover experiment uses the pinned SDK’s authenticated start request, then checks only that browser’s detail for a live CDP ticket. The earlier six-host schedule used the SDK’s fleet check followed by a detail request. Both include persona creation, readiness and connection time. Keep single-host diagnostics separate from the six-host comparison.
- The study does not rank the hosts.

> **Important**
> Round trip depends mostly on the distance between the runner and each host's Region. Script and first-page times also depend on the distance between each host and the test site, because each host's browser loads the pages itself. The benchmark cannot set or verify either distance. The report prints the runner's location as you declared it in `BENCH_RUNNER_REGION`. Compare runs only from the same runner location.

**Reading the figures**

- **Pass rate.** One short script passes almost every time. The column shows whether a host ran it reliably. It does not show what a host can do.
- **First page** includes the same 0.5-second pause on every host, which the sign-in check uses in every study.
- **Cost.** A run this short mostly shows each host's billing step. Browser Use bills a one-minute minimum, so its cost per run is higher than its hourly rate suggests. Its bandwidth is not measured, so its figure is a partial subtotal. Kernel bills only the time a CDP connection is active, so its billed time is shorter than the other hosts' session time. Anchor Browser charges $0.01 for every session it creates, which is most of the cost of a run this short. Like Browser Use, it bills bandwidth separately when run without its proxy, so its figure is also a partial subtotal.
- **Oya's hand-over** includes one extra request that creates the no-proxy identity. See the note under [Controls](#controls).
- **Browser builds.** Hosts rarely run the same Chromium build, so a report usually carries the "different browser_build" exclusion and is diagnostic.

**Not tested**

- Any task other than 344.
- Kernel's in-VM Playwright, Oya's `play()` and vendor caches. These stay in the reuse and native replay studies.
- Proxies, CAPTCHA solving, parallel sessions, warm pools and session reuse.
- Headful and headless rendering, which this study does not control.

## Metrics

| Measurement | Meaning |
| --- | --- |
| `fixture_ms` | Time to provision and initialize a disposable site, or to restore the external fixture. On the shared hosted site this includes any wait for a turn. |
| `startup_ms` | SDK session creation through CDP connection, sign-in and dashboard checks. Capped at 90 seconds. Equals `handover_ms` + `ready_ms`. |
| `handover_ms` | SDK session creation through a working CDP connection from the runner. |
| `ready_ms` | That connection through the signed-in dashboard, including the same 0.5-second pause on every host. |
| `completion_ms` | The first observation through the final answer or the solve deadline. Includes model requests, page snapshots, actions and waits. |
| `model_ms` | The sum of Gemini request times as seen by the client. Included in `completion_ms`. |
| `elapsed_ms` | After fixture setup, the time through execution, release, grading and fixture cleanup. |
| `input` | The sum of Gemini `promptTokenCount` across calls. |
| `output` | The sum of `totalTokenCount` minus `promptTokenCount`. Includes reasoning. |
| `tokens_per_success` | All measured tokens from all attempts, divided by the number of passes. Failed attempts still consume tokens. |

For a disposable Docker site the runner waits for the pinned image’s initializer to exit successfully, confirms the service is ready and checks a synthetic login. The initializer flushes Magento’s cache. Starting a browser while the flush is pending can charge the next cache rebuild to the host. This wait counts in `fixture_ms`. When comparing versions of the fixture, also report the median of each trial’s `fixture_ms + startup_ms` to include the full wait. The shared hosted site manages its own readiness.

The private attempt journal records `readiness_ms` for navigation, the dashboard marker, menu initialization and loading-mask clearance. These phases exclude context creation, viewport checks and the fixed pause. Docker trials also record `setup_relay` when preparation ends and `trial_relay` after cleanup. These snapshots separate synthetic login from other fetches and fulfillment, with counts and bounded error categories. They contain no request URLs, headers, cookies or response bodies. Cancellation can leave a phase incomplete. Only the existing complete trial measurements feed published scores.

**How the summary is computed**

- **Median startup and completion** use only task-round pairs in which every provider passed. A provider cannot improve its time by failing the hard cases.
- **Per-attempt timings** include failures.
- **Unknown usage** stays unmeasured. It is never estimated.

**Reuse study only**

- **Replay speedup** is the median of fresh seconds divided by optimized seconds, within one provider.
- **Net seconds saved** subtracts conversion time.
- **Full replay time** starts before the dashboard observation and ends after Gemini extracts the live answer. It includes observation, any sidecar startup during replay, navigation and the final extraction. Browser startup and fixture time appear separately.
- **`replay_request_ms`** is the time that Oya's `play()` took to run the playbook's Playwright code on the controller's page. Runs made before Oya SDK 0.3.0 also carry `replay_timings`, the server's own step timings. These overlap with the full time and must not be added to it. Provider comparisons use the complete elapsed time.
- A dashboard answer can require zero actions. It is then counted as unsaved.

## Reading a report

A report is either **matched** or **diagnostic**.

A report is diagnostic when any of the following is true:

- The observed browser builds differ.
- The returned model versions differ.
- The initial observation hashes differ.
- The schedule is incomplete.
- Usage is missing.
- Provider placement is unverified.
- A cleanup or infrastructure failure occurred.

A diagnostic run exits with a nonzero status and still saves every measurement.

> **Important**
> Do not claim a winner on mismatched conditions.

**Startup failures.** A browser that fails to start produces no usable answer. The summary divides passes by logged attempts, including startup errors, so a startup error can appear as 0% even though the agent never saw the task. Check each attempt's phase, outcome and exclusions before you read the pass percentage, and treat a startup error as unscored for a capability comparison.

**Observation hashes.** The hash covers the masked, truncated view that was sent to the agent. Equal hashes mean that the first pages matched as the agent saw them. The hash cannot prove that hidden database state was identical, and a different hash cannot tell you what changed.

**Transport.** Keep results from the hosted site, a local Docker copy and your own HTTPS deployment separate. The network path differs in each.

## Evidence and verification

The private `runs/<timestamp>/` directory contains `plan.json`, `attempts.jsonl` and `summary.json`. Inspect these before you share them. They include checksums, per-step observation and response hashes, timings, usage and outcomes. Credentials, session URLs, raw pages and raw answers are omitted.

**To verify a run offline**

```sh
make bench ARGS="--verify runs/TIMESTAMP"
```

Verification checks the code, the dependency lock, the dataset, the prompt and attempt hashes, the seeded schedule and the summary calculations. Use the matching source revision.

Verification cannot authenticate a publisher, prove that the reported requests happened, or regrade answers that were discarded.

**To publish a result**

- Publish the commit, the image digest, the Region, the account settings and the task selection alongside the sanitized files.
- Publish every attempt, including failures.

**To replicate a result**

- Use the same revision, deployment settings, seed, tasks and rounds with your own keys, and report exclusions alongside the numbers.

## Estimated cloud cost

The runner reports **marginal USD at public rates**, before subscriptions, included allowances and credits. These are estimates from timing. No account invoice is queried.

The clock starts at the SDK create request and ends after release, including startup and sign-in. Kernel uses the active CDP interval, because disconnected idle time is excluded. SDK and network latency can differ from a vendor's own metering. Fixture reset, local compute and grading are excluded.

| Published plan | Browser time calculation |
| --- | --- |
| [Oya Developer overage](https://oyabrowser.com/pricing) | $0.10 per hour, prorated by measured milliseconds. No published rounding step is assumed. |
| [Browser Use Cloud](https://browser-use.com/pricing) | $0.06 per hour, rounded up by minute with a one-minute minimum. Proxy-off bandwidth costs $0.20 per GB. Unobserved egress leaves a partial subtotal. |
| [Browserbase Developer overage](https://www.browserbase.com/pricing) | $0.12 per hour, by millisecond. |
| [Steel Launch](https://steel.dev/pricing) | $0.10 per hour, rounded up by second. |
| [Kernel headful](https://www.kernel.sh/ai-library/kernel-vs-browserbase-2026) | 8 GB × $0.0000166667 per GB-second, active time rounded up by second. |
| [Anchor Browser usage](https://docs.anchorbrowser.io/pricing) | $0.01 per session created, plus $0.05 per hour, rounded up by minute. The page says "nearest full minute"; rounding up is this benchmark's assumption. Proxy-off bandwidth costs $0.20 per GB. Unobserved egress leaves a partial subtotal. Read 2026-12-14. |

For example, 15 seconds at Browserbase's Developer overage rate costs 15 ÷ 3,600 × $0.12 = **$0.00050**. The same time on Browser Use costs **$0.00100** before bandwidth.

The rate card is dated 2026-12-13 UTC. [Gemini 3.6 Flash Standard](https://ai.google.dev/gemini-api/docs/pricing), through December 31, 2026, costs $0.75 per million uncached input tokens, $0.075 per million cached input tokens, and $3.75 per million output tokens including thinking. The runner prices the model version that was returned. Other model IDs and missing metadata stay unmeasured.

**How cost per success is computed**

- Cost per success divides all attempted spend, including failures, by the number of passes.
- Within a reuse pair, compare first + fresh with first + optimized. The three-arm study spends the first charge once.
- Conversion runs between sessions with no model calls and no browser time. It is reported separately, in milliseconds.
- Deterministic actions assume no separate hosted agent calls and no feature fee. The shared extraction call is metered once, in the Gemini charge.
- A missing required charge suppresses total-dollar savings.

Source URLs, plan, units, rounding and attempt-level estimates travel with the evidence. The native replay study reports no cost.

## Limitations

- **Subset of WebArena.** Only 86 read-only shopping_admin tasks are eligible. Tasks that write data are not covered.
- **One model.** Every result depends on the Gemini model that you selected. A different model can change every figure.
- **Shared agent, not native agents.** The baseline and reuse studies measure a shared Gemini agent on different hosts. A lower token total can reflect different page text, fewer decisions or different reasoning lengths. It cannot establish that one vendor's own page representation saves tokens.
- **Provider placement.** The benchmark cannot set or verify where a provider hosts a browser. Latency depends on it.
- **Model variance.** The seed controls the schedule. It cannot make an external model give the same response twice.
- **Estimates, not invoices.** Costs are computed from public rates and measured time.
- **Vendor features change.** The "not offered" and "not measured" rows in the native replay study reflect vendor documentation on the dates shown.

To measure Oya's context savings separately, use a matched-state experiment: freeze the browser state and the task, gather each system's own observation at the same point, count those observations with the same tokenizer, and then check answer quality under identical budgets. Keep that evidence separate from host timings.
