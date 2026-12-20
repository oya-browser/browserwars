<!-- How the hosted-browser experiment executes one official WebArena task. -->
# Following one BrowserWars trial

**Question.** What happens when the same Gemini agent tries the same WebArena task through different hosted browsers?

The runner uses CDP, the Chrome DevTools Protocol. Each provider SDK handles the cloud session. Playwright drives the page over CDP. Gemini decides which action to take. The WebArena Verified evaluator scores the final answer. Those are four separate roles.

The machine running Python also runs the Docker site. The remote browser renders Magento. Google receives a text representation of the page, the instructions and turn history. The cloud browser never receives the Gemini key.

## Where each request goes

```mermaid
sequenceDiagram
    participant R as Python runner
    participant D as Docker Magento
    participant S as Provider SDK
    participant C as Cloud browser
    participant G as Gemini
    participant W as WebArena grader
    R->>D: Create clean site and check synthetic login
    D-->>R: Dashboard ready
    R->>S: Start one session
    S-->>R: Secure CDP endpoint and optional headers
    R->>C: Connect over CDP and open /admin
    C->>R: Intercepted HTTP request
    R->>D: Forward to fixed loopback port
    D-->>R: Response and synthetic cookies
    R-->>C: Fulfill the intercepted request
    R->>C: Verify viewport and dashboard
    loop Up to 30 turns or 120 seconds
        C-->>R: Accessibility snapshot
        R->>G: Instructions, history and observations
        G-->>R: One JSON action or answer and token counts
        opt Action
            R->>C: Playwright operates a named control
        end
    end
    R->>C: Close browser connection
    R->>S: Release session
    R->>W: Grade final answer with navigation metadata
    W-->>R: Score
    R->>D: Remove trial container and network
    R->>R: Append sanitized attempt record
```

This diagram shows the normal automatic Docker path. A setup failure exits early. If an action triggers another page request, that request goes through the same relay.

## 1. Choose the task and freeze the plan

Start in [run.py](run.py), at `main()`. The default action is a plan. A live run requires `--run`. [settings.py](settings.py) reads the private file beside the CLI. [constants.py](constants.py) holds the provider key names, viewport, time limits, default model and pinned Docker image. The dependency versions are in [pyproject.toml](pyproject.toml) and [uv.lock](uv.lock).

[workload.py](workload.py) loads the task data bundled with WebArena Verified 1.2.3. Its filter accepts 86 read-only retrieval tasks that start on the Magento admin site and have one answer-based evaluator. The default run selects **one** of these, task 41.

> Get the top 1 search term(s) in my store

The runner builds one prompt from the task intent, answer schema and common rules. It does not show Gemini the expected answer. For this task, the requested data is an array of strings. To inspect the exact generated prompt offline, run the following in `bench/hosts` after installing dependencies.

```sh
uv run --frozen python -c 'from workload import tasks; print(tasks()[0][41])'
```

[study.py](study.py) builds the schedule. Each task gets a seeded permutation of the providers. The runner rotates that order one position each round. With four providers and four rounds, each appears first, second, third and fourth exactly once. Input provider order matters even with the same seed. Trials are serial.

`manifest()` records the schedule, model request, budget, dependency versions, transport and fingerprints of the code, lockfile, data, prompts and fixture settings. The seed controls scheduling. It cannot guarantee that an external model will generate the same response.

## 2. Start a new site

[runner.py](runner.py) calls `_attempt()` once per schedule entry. [fixture.py](fixture.py) selects the automatic or external mode.

With the WebArena fields blank, [docker_site.py](docker_site.py) starts a dedicated network and a fresh Magento container from the same image digest every time. The container's initializer configures the virtual address `http://webarena.test/`. Only the application port is bound to a random local loopback port. The controller checks the synthetic admin login and dashboard before requesting a paid session. The time spent here is `fixture_ms`.

A remote browser cannot use the runner's loopback address directly. [relay.py](relay.py) solves this by handling intercepted requests on the runner. It accepts only the designated origin and permitted HTTP methods, uses a trial-specific cookie jar and forwards to the fixed loopback port. For document redirects it returns an immediate same-site navigation so Playwright intercepts the next request too. Server errors invalidate the trial. This transport includes the cost of moving page traffic over the remote connection.

With an external deployment, the cloud browser can use direct HTTPS instead. Keep those results separate. That mode has different networking and reset assumptions.

## 3. Where the SDK ends and CDP starts

[providers.py](providers.py) maps provider IDs to adapters. Each returns an in-memory endpoint and registers a release operation. Credentials and connection URLs stay out of result files.

| ID | Session creation | Release |
| --- | --- | --- |
| oya | AsyncOya browser.start with oya-cloud | Stop only the owned session or end the borrowed lane |
| browser-use | AsyncBrowserUse browsers.create, then browsers.connect for a ticket | browsers.stop |
| browserbase | AsyncBrowserbase sessions.create with the project ID | sessions.update with REQUEST_RELEASE |
| steel | AsyncSteel sessions.create | sessions.release |
| kernel | AsyncKernel browsers.create | browsers.delete_by_id |
| anchor | AsyncAnchorbrowser sessions.create_session | sessions.delete_session |

The common attachment point is `_drive()` in [runner.py](runner.py). It calls `pw.chromium.connect_over_cdp(endpoint.url, headers=endpoint.headers, ...)`. No vendor-specific agent gets the task. A successful WebSocket connection alone does not establish compatibility. The runner also needs a browser build identifier, a fresh isolated context, page creation, request interception, response fulfillment, accessibility inspection and actions.

[agent.py](agent.py) creates the page with en-US locale, UTC timezone, device scale factor 1 and blocked service workers. It sends `Emulation.setDeviceMetricsOverride` before navigation and after dashboard readiness, then reads `innerWidth` and `innerHeight`. The measured viewport must be 1280 × 900. A provider's reported screen size may include window controls.

## 4. What Gemini sees and does

The first turn contains the shared prompt and a text snapshot of the page body from Playwright's `aria_snapshot()`. The runner removes URL lines, masks Magento key segments and caps each observation at 32,000 characters. It does not send a screenshot, raw page HTML, the expected answer or the provider's name as part of the task instructions.

A snapshot describes accessible roles, names, states and page text. If the dashboard already displays the top search term, Gemini can answer in one turn without clicking. Otherwise it might request an action like this illustrative example.

```json
{"action":"click","role":"link","name":"Reports","index":0}
```

`act()` resolves that control by role and exact accessible name. It can click, fill, select, press Enter or wait. The next turn includes history, an updated snapshot and feedback when an action failed. The complete history is resent on each call. An extra turn can therefore add many input tokens even when the final answer is short.

`generate()` calls Google's generateContent endpoint with temperature zero, JSON response mode and at most 2,048 generated tokens per call. The whole solve has a 120-second deadline and 30-call cap. A final response uses the following structure, with the value supplied by the agent.

```json
{"task_type":"RETRIEVE","status":"SUCCESS","retrieved_data":["<observed term>"]}
```

These examples explain the interface. The exported files contain hashes of model replies, so they cannot establish the precise actions in a historical trial.

## 5. Decide whether the answer passed

[workload.py](workload.py) calls WebArena Verified's `evaluate_task()` with the task ID, answer and reduced navigation events. A score of 1 is a pass. A wrong answer is a failure. A grader error is an infrastructure problem. The model does not award its own score. These retrieval tasks do not grade the route the browser took.

A failure to start the browser produces no usable answer. It is important to check the attempt's phase, outcome and exclusions before reading the raw pass percentage. The current summary divides passes by logged attempts, including startup errors. A startup error can appear as 0% there, even though the agent never saw the task. Treat it as **unscored** for a capability comparison.

## 6. Read the numbers

| Measurement | Meaning |
| --- | --- |
| fixture_ms | Provision and initialize a disposable site or restore the external fixture. On the shared hosted site this includes any wait for a turn. |
| startup_ms | SDK session creation through CDP connection, login and dashboard checks. Capped at 90 seconds. |
| completion_ms | First observation through the final answer or solve deadline. Includes model requests, page snapshots, actions and waits. |
| model_ms | Sum of client-observed Gemini request times. Included in completion_ms on completed tasks. |
| elapsed_ms | After successful fixture setup, time through execution, release, grading and fixture cleanup. On a setup error it records time spent trying to prepare the site. |
| input | Sum of Gemini promptTokenCount across calls. |
| output | Sum of totalTokenCount minus promptTokenCount. Includes reasoning and can exceed visible answer length. |
| tokens_per_success | Total measured input and output from all attempts divided by passed attempts. Failed attempts still consume tokens. |

Example from a Browser Use attempt on task 41. The runner recorded 2,240 input tokens and 566 output tokens, totaling **2,806**. Startup took 10.780 seconds and solving took 3.833 seconds. Adding them gives **14.613 seconds** from the start of provisioning the browser to the answer, excluding fixture preparation, grading and cleanup. This is one observation, not a provider average.

[study.py](study.py) computes median startup and completion time using only task-round pairs in which every participant passed. A provider cannot improve its time by dropping difficult cases from its own sample. Missing usage is unmeasured. A comparison is diagnostic if its schedule is incomplete, browser builds differ, initial observation hashes differ, returned model versions differ, usage is missing, placement is unverified or the runner encounters an infrastructure or cleanup failure.

The observation hash is calculated after masking and truncation. Equal prompt hashes mean the same static instructions. Different observation hashes mean the first pages sent to Gemini were different in some way. The hashes cannot tell us exactly what changed. Even a small timestamp difference can change a hash. It is unsafe to infer the cause from token counts alone.

## 7. Audit the run

The default output directory is `runs/<UTC timestamp>/`. Keep each study separate, especially when the provider list or code changes.

| File | What to inspect |
| --- | --- |
| [run.py](run.py) | Flags, input checks and plan, report and verification entry points |
| plan.json | Exact task order, requested Gemini model, image, transport, fixed settings, versions and hashes |
| attempts.jsonl | One line per attempted trial, including failed setup, actual model version, observed build, usage, timing and per-turn hashes |
| summary.json | Per-provider and per-task results, errors and exclusions |

Use the matching source revision for offline verification.

```sh
cd bench/hosts
uv run --frozen python run.py --verify runs/TIMESTAMP
```

[evidence.py](evidence.py) checks the plan, eligible tasks, order, prompt hashes, code and lockfile fingerprints, attempted schedule prefix, per-attempt hashes and recomputed totals. It does not authenticate a publisher or regrade answers that were deliberately discarded. Independent replication means running the same protocol with your own accounts and reporting exclusions alongside the numbers.

The example four-provider study uses this plan. Remove `--dry-run` and add `--run` only to start billable trials.

```sh
uv run --frozen python run.py --providers steel kernel browser-use browserbase --tasks 41 --rounds 4 --seed 42 --dry-run
```

## What the comparison can establish

This experiment measures a **shared Gemini agent on different cloud hosts**. The same Playwright observation function runs on every host. It does not invoke Oya's optimized control-plane observation API or the other providers' native agents. A lower token total here may reflect different page text, fewer decisions or different Gemini reasoning lengths. It cannot establish that one vendor's native representation saves tokens.

To measure Oya's context savings separately, use a matched-state experiment. Freeze the browser state and task, gather each system's native observation at the same point, count those observations with the same tokenizer, then check answer quality under identical budgets. Keep that evidence separate from host timings.
