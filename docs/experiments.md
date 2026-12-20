<!-- Separate research utilities retained for reproducing historical experiments. -->
# Offline research utilities

These utilities predate the eight-study [public report](https://browserwars.ai/). They have separate inputs and outputs. Run commands at the root of this repository.

## Oya input-context experiment

Keep the Oya checkout next to browserwars or set OYA_SOURCE. Use a trusted, clean checkout.
The recorded revision is in frontend/app/benchmark/evidence.json. Use the three exact mock
forms under qa/portal-mocks/server/src/views/templates and the real server/src/modules/agent/context.ts.

- Run `bun bench/run.mjs` for a fresh **offline** report. This replaces the bundled evidence.
- For Gemini, put GEMINI_API_KEY and GEMINI_MODEL in this directory’s ignored .env.local.
  Run `bun --env-file=.env.local bench/run.mjs --gemini`. This sends up to six text inputs to
  Google’s countTokens endpoint. It makes no generation calls. Keep secrets outside frontend.
  An API error stops further calls and writes a partial report with a failing exit status.
  Review the change before release. To reproduce locally, build again or start the dev server.

Each input is one JSON string including three copies of the same unrendered HTML template.
This is a controlled stress test. It cannot predict billed tokens, task accuracy or savings
against a competitor. Local counts include escaping, role fields and tool call metadata.
Hashes cover exact UTF-8 strings. Short reads can produce identical inputs.

## Matched research protocol v2

The CLI generates and scores research plans. It does not provision browsers or run third-party
agents. All observations are supplied locally, never uploaded. The sample has five pairs and
provides descriptive results only. No cross-workload winner or statistical significance is implied.
For independent replication, preserve the original plan, repository revision, hashes, exact model
release, price table, private traces and the list of all attempted studies, including failures.

### 1. Register the comparison

Run these commands from the root.

```sh
bun bench/plan.mjs --list
bun bench/plan.mjs Carelon Steel Enterprise 'Verified completion' Chromium 123.0 > plan.json
```

The version in the example is illustrative. Replace it with the actual build on both systems.
The command takes workload, peer, board, metric, engine and build. A two-argument portal/peer
command defaults to Enterprise. Legacy v1 summaries are excluded. One plan covers one exact
case, release, metric, engine, build and peer. Availability in a menu does not imply an adapter
or provider supports that pairing. If the fixed stack cannot be reproduced, record unsupported
rather than changing the host, agent, model, driver, engine or hardware.

- For Browser Use, Stagehand and Skyvern, change only the agent on the fixed Oya host.
  For tools, compare Oya MCP with the selected interface on the same host and agent loop.
  For host providers keep the Oya agent or model-free test script fixed.
- Fill in the ISO date, participant versions, fixedVersion, taskId, startingState, region and
  exact build in selection and settings. Identifiers are short public labels, never credentials.
  Pin the model release, maxCalls, timeoutMs and concurrency. Scripts have no model and zero calls.
- Fill in lowercase SHA-256 hashes of the fixture, prompt, grader, settings and pricing artifacts.
  Use the digest of an empty byte string for an inapplicable artifact. The settings artifact
  includes OS, hardware allocation, viewport, region, network conditions, cache state, tool
  policy, sampling interval, reset procedure, replay mode, model decoding options and fault script.
- Keep the original random seed. Each of five bits determines the first participant in a pair.
  Both starting sides must occur. Keep outcome null in every blank row.

```sh
bun bench/score.mjs < plan.json
```

Save the returned lock separately **before** collecting observations. It hashes the JSON metadata
and scheduled order, including key order. Keep that order. A lock is a commitment only if recorded
independently. Changing the plan and recomputing the lock defeats preregistration.

### 2. Collect one pair at a time

Run in assigned order, resetting state between participants. Match every observed setting to the
plan using independent logs. Populate observed from those logs, version from the running participant
and trace with the unique SHA-256 of its private trace including run ID and timestamps. Retain
failed attempts and stop on quota errors. Do not retry, switch models or silently drop failures.

Use only authorized test fixtures for access and verification. Use synthetic identities, official
test challenges and fixed human-response delays. For the Oya mock portals use the corresponding
qa/portal-mocks/client case and a fresh isolated instance. Verify the submitted fields, reference
and status in /mock/state. Never reset a shared server. For public suites pin one task ID,
dataset version and evaluator. Do not claim a full-suite score from a subset.

Record outcome as pass, fail, timeout, challenge, captcha, denied or error. A pass requires the
expected state, which can be a safe refusal on an authentication case. For access, use the first
observed gate, with captcha a subtype of challenge. For the false-positive metric every visit
must be known legitimate. Errors and timeouts make gate rates inconclusive.

- Measure wallMs from dispatch to verification, calls as model invocations and input/output as
  total tokens including cache reads and reasoning where applicable. Exclude the grader.
  Cross-check per-run usage with isolated Oya per-key counters. Script-only runs use three zeroes.
- In economics or replay cost studies include all model, host, network and intervention costs
  in integer millionths of a US dollar per attempt (costMicros). Keep recording costs separate.
- For external measurements supply value in the displayed unit on passes only. Leave it null
  for calculated metrics. For P95/P99 provide 100–500 positive timing samples in milliseconds
  per success in samples, equal counts across trials. Otherwise leave samples empty.
- Judge replay recordings from equivalent tasks separately from fresh runs. Model-free replays
  cannot use fallback. Freeze the fault, repeat count and registration before collecting results.

### 3. Score and audit

```sh
bun bench/score.mjs REGISTERED_SHA256 < results.json
```

The CLI verifies a supplied lock. Without it, the CLI checks internal consistency only. Keep private raw traces, accounts and secrets out of the JSON.

Rates use all five attempts. Token and cost ratios include failures in the numerator. Efficiency
is successes per million tokens. Medians use only jointly successful pairs and display sample size.
Latency tails use nearest rank within each batch, then the median across jointly successful pairs.
A missing denominator leaves the pair unranked. Differences are Oya minus peer, with rates in
percentage points. Inspect failures and per-pair differences before interpreting any rank.
A self-reported manifest cannot prove a trace or enforce honest execution by itself.
