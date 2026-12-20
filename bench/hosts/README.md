<!-- Entry point for researchers: what the hosted-browser benchmark is and how to run it with one command. -->
# BrowserWars on WebArena Verified

BrowserWars compares browser agents and infrastructure across six hosts. The [public report](https://browserwars.ai/) includes three WebArena studies and five controlled infrastructure studies. You can [view the report locally](../../README.md#getting-started) without accounts or keys.

**Topics**

- [How it works](#how-it-works)
- [Prerequisites](#prerequisites)
- [Getting started](#getting-started)
- [Choosing a study](#choosing-a-study)
- [Understanding the output](#understanding-the-output)
- [Verifying a run](#verifying-a-run)
- [Troubleshooting](#troubleshooting)
- [Related information](#related-information)

## How it works

The baseline uses the same Playwright client, model and site on each host. The native study lets each provider navigate with its own agent. The script uses fixed Playwright steps. All three use [WebArena Verified](https://servicenow.github.io/webarena-verified/) to grade the resulting answers. Browser builds, network paths and starting states can differ. See [Benchmark method](METHOD.md) for controls and limits.

The [infrastructure studies](#infrastructure-studies) use a local fixture within the remote browser. They require no model or hosted WebArena site.

## Prerequisites

For a live baseline, prepare the following. You can preview plans with just Git, Make and uv.

- **[uv](https://docs.astral.sh/uv/)**, which installs Python 3.12 and the locked dependencies for you.
- **`make`** and **Git**.
- **A Gemini API key** from Google AI Studio.
- **An API key for each provider that you want to compare.** You need at least two providers. Use dedicated test accounts and set a spending limit on each.

You do not need Docker, a cluster or a server. The browsers run in each provider's cloud, and the test site is hosted at `webarena.oyabrowser.com`.

## Getting started

**To run the benchmark**

1. Clone the repository and open it.

   ```sh
   git clone https://github.com/oya-browser/browserwars.git
   cd browserwars
   ```

2. Run the setup command. It installs the locked dependencies, creates your private settings file, and prints the study plan. This step is free.

   ```sh
   make bench
   ```

3. Open `bench/hosts/.env` in a private editor. Add `GEMINI_API_KEY` and the keys of the providers that you want to compare. For the name of each setting, see [Configuring credentials](SETUP.md#configuring-credentials).

4. Start the study.

   ```sh
   make bench ARGS="--run"
   ```

After the first setup, step 4 is the only command that you need.

> **Important**
> `--run` starts billable work. The default study uses up to 30 cloud browser sessions and 900 Gemini calls. Without `--run`, the command only prints the plan.

> **Note**
> Everyone shares one test site, and one trial uses it at a time. The runner might wait up to 30 minutes for its turn. No browser is started while it waits. The site is reset to the same synthetic data before every attempt, so nothing that you or anyone else does there persists.

**To run a small pilot first**

- Run one round with two providers. This uses two browser sessions.

  ```sh
  make bench ARGS="--providers oya steel --rounds 1 --run"
  ```

`ARGS` passes any option to the command line interface (CLI). To see every option, run `make bench ARGS="--help"`. To list the tasks that you can select, run `make bench ARGS="--list"`.

## Choosing a study

The runner supports four WebArena modes, including the earlier reuse experiment. The public report excludes that experiment. Each study has its own results. See also the five [infrastructure studies](#infrastructure-studies).

| Study | Question it answers | Command |
| --- | --- | --- |
| Baseline (default) | With the same agent on every host, which host starts faster, finishes faster and passes more often? | `make bench ARGS="--run"` |
| Reuse | When the same task is repeated, how much time does a saved sequence of actions save on each host? | `make bench ARGS="--study reuse --run"` |
| Native replay | What share of each agent's first-run passes pass again in a fresh session with zero model calls during navigation? Gemini reads the final answer afterward. | `make bench ARGS="--study native --run"` |
| Same script | With no model involved, how long does each host take to hand over a browser, load the first page and run the same Playwright script, and what does that run cost? | `make bench ARGS="--study script --run"` |

Each WebArena mode runs one pilot task by default. To run all 86 read-only tasks in the baseline, reuse or native replay study, add `--all`. The same-script study runs task 344 only. Read [Running the full read-only suite](METHOD.md#running-the-full-read-only-suite) first: it is more than a day of billable work per round.

The reuse and native replay studies need two extra integrations. Install them once:

```sh
make bench-extras
```

This command requires Node.js 22 or later, npm and Git. For details, see [Installing the optional integrations](SETUP.md#installing-the-optional-integrations).

For what each study measures and how to read it, see [Benchmark method](METHOD.md#studies).

## Understanding the output

The CLI prints a summary when the study ends and writes the evidence to a private directory, `bench/hosts/runs/<UTC timestamp>/`.

| File | Contents |
| --- | --- |
| `plan.json` | The exact task order, model, site image, fixed settings, dependency versions and hashes. |
| `attempts.jsonl` | One line per attempt, including failed setups, with timings, token usage, the observed browser build and per-step hashes. |
| `summary.json` | Results per provider and per task, with errors and exclusions. |

Credentials, session URLs, raw pages and raw answers are never written to these files.

A report is marked **diagnostic** when its conditions were not matched, for example when browser builds differ, the schedule is incomplete, or provider regions are unverified. A diagnostic run exits with a nonzero status and still saves every measurement. Do not claim a winner from a diagnostic report. For the full rules, see [Reading a report](METHOD.md#reading-a-report).

## Verifying a run

You can check a run directory offline, without credentials.

```sh
make bench ARGS="--verify runs/TIMESTAMP"
```

Verification checks the code, the dependency lock, the dataset, the prompt and attempt hashes, the seeded schedule and the summary calculations. It cannot prove who published a run or that the reported requests happened. To replicate a result independently, use the same revision, settings, seed, tasks and rounds with your own keys.

## Troubleshooting

**The plan lists missing settings**

The named variables are empty in `bench/hosts/.env`. Only the providers that you select need keys. Select fewer providers with `--providers`, or add the keys.

**The runner waits on "Hosted WebArena is in use"**

Another trial holds the shared site. The runner waits up to 30 minutes and then stops, keeping what it recorded. If a runner was killed, the site frees itself within about 7 minutes.

**The study exits with a nonzero status but printed results**

The report is diagnostic. Read the exclusions that it lists. Unverified provider regions are the most common cause.

**A provider shows a startup error**

The session did not reach the signed-in dashboard within 90 seconds. The attempt is recorded as unscored for that provider. There is no automatic retry and no fallback provider.

**An interrupted run left a session open**

Check the provider's dashboard and release any session that is still running before you start a new study. If `pending.json` exists in the run directory, review it privately. For details, see [Cleaning up](SETUP.md#cleaning-up).

**An integration shows as unavailable**

The reuse and native replay studies need `make bench-extras`. A missing integration skips only that provider's arm.

## Related information

- [Setting up BrowserWars](SETUP.md): credentials, test site options, optional integrations and cleanup.
- [Benchmark method](METHOD.md): what is measured, the controls, the three studies, cost estimates and limitations.
- [Following one BrowserWars trial](WALKTHROUGH.md): the call flow and source files for a single attempt.
- [Hosted WebArena deployment](../../infra/webarena/README.md): how the shared test site is run.

## Infrastructure studies

These commands print offline plans from `bench/hosts`. They need no keys, model or hosted WebArena site.

```sh
.venv/bin/python run.py --study compatibility
.venv/bin/python run.py --study persistence
.venv/bin/python run.py --study transfer
.venv/bin/python run.py --study idle
.venv/bin/python run.py --study concurrency --providers steel --plan-label Launch
```

Use `--providers` to restrict a plan. Adding `--run` starts **billable cloud sessions**. Check the maximum session count before running. Concurrency requires one host and its actual public plan name. Each invocation takes one observation per selected host. All five protocols load an intercepted HTTPS test document via CDP. They do not visit public test sites.

| Study | Observation |
| --- | --- |
| Compatibility | Form submission, frame interaction and shadow DOM activation. A null check means the interaction raised an error. |
| Persistence | Verify a synthetic persistent cookie and local storage marker. Release, wait 10 seconds, then read both in a new session using the same temporary provider profile. Late profile saves may affect results. |
| Transfer | Send a 64 KiB in-memory file over CDP and read its bytes back over CDP. Check SHA-256 both ways. Timings include protocol overhead. This measures neither the vendor file API nor a browser download manager. |
| Idle | After 60 seconds with CDP attached and no commands, time a single evaluation. |
| Concurrency | Start two browsers together and hold them until both attempts finish. Count ready fixtures. Only two successful starts have an all-ready time. |

Private run directories contain the plan, atomic progress and a summary after a complete schedule. A measured outcome can include a failed check. A timeout or unavailable outcome has no score. If a run stops with a pending host or uncertain cleanup, inspect the provider dashboard for leftover sessions and temporary profiles before considering another run. Never combine interrupted attempts with a later run. The WebArena offline verifier handles a different evidence format.
