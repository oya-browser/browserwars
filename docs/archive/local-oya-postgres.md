<!-- Local Oya performance diagnostics. Keep these out of the multi-provider report. -->
# Local Oya with PostgreSQL 16, December 15, 2026

> Historical engineering notes from Oya Browser. See the [current studies](../../README.md#choose-a-study) for the published comparisons.

The database change reduced command admission time. Reusing reply text reduced relay processing time. Neither result establishes an end-to-end lead. Keep deployment and network tuning on hold.

## WebArena task 344

BrowserWars used the same local Oya image, a loopback control plane, a local PostgreSQL 16 instance, a fresh WebArena container per trial, and the official grader. The Oya server started from commit `27b53479`. Each stage adds one change. Handover measures attachment to an existing browser. There was no model call.

| Stage | Scheduled results | Extra passes | Attach ms | Dashboard ms | Script ms | Command p50 ms | Command p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 5/6 | 1 | 66 | 12,793 | 1,196.5 | 4.349 | 6.870 |
| Add migration 032 | 6/6 | 0 | 49.5 | 12,086 | 1,182.5 | 3.734 | 5.063 |
| Add relay change | 4/5 | 2 | 63 | 12,586 | 1,221.5 | 4.742 | 9.411 |

Both failures occurred during setup in the BrowserWars WebArena relay before the dashboard was ready. The original six-round schedule failed on its last attempt. The combined schedule stopped at the fifth attempt. The precise cause is unknown. Extra attempts are separate runs. All 18 graded attempts passed, and no WebArena release reported an error.

Timings include all six successes per stage. Attach, dashboard and script columns are medians. Command percentiles pool 20 sequential no-op calls per success, using the nearest rank for p95. The report's usual median of rounded round medians was 4, 4 and 5 ms. Without extra trials the pooled medians were 4.215, 3.734 and 6.386 ms. Integration tests competed for resources during the first two combined trials. Do not infer causality from differences between stages.

## Component checks

- In a separate database, four blocks ran in original, updated, updated, original order. Each block discarded 100 warmups and timed 1,000 parameterized admission and settlement pairs with separate commits. Median admission times were 592, 514, 540 and 585 microseconds. Settlement took 578, 556, 578 and 579 microseconds. The settlement function was unchanged.
- With the relay held fixed, alternating the PostgreSQL function on an intercepted form gave 4.954 ms original versus 4.977 ms updated across 240 commands per version. A faster database call did not reliably reduce overall command latency.
- Alternating relay implementations in one Node process for 12 paired rounds reduced median dispatch and parse time from 0.76 to 0.60 microseconds for small replies, 71.8 to 66.2 for a base64 file and 173.5 to 98.9 for Unicode text. The new implementation won 12, 10 and 12 rounds respectively.

## Relay cross-check

With migration 032 applied, the browser and server restarted for each block in changed, original, original, changed order. The intercepted form used 240 commands and 12 transfers and playbook replays per version. All completed blocks passed integrity, interaction and replay checks. A first attempt before the matched restarts stopped with an SDK error (`OyaError`) after three rounds. Its samples are saved separately. Its cause is unknown.

| Relay | Command p50 ms | Command p95 ms | Form, frame and shadow DOM ms | Upload ms | Download ms | Replay ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 5.460 | 8.642 | 403.5 | 34 | 31 | 92 |
| Reuse text | 5.612 | 7.352 | 425 | 33 | 31 | 92 |

Reply processing became cheaper, but the overall median and interaction time rose in this check. Before deploying, reproduce the startup failures and profile the remaining time inside Oya's browser and gateway under steady load. Leave network testing for last.

## Local browser checks

| Stage | Form, frame and shadow DOM ms | Upload ms | Download ms | Saved playbook ms | Two workers ms | After 60 s idle ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 715.5 | 64 | 59 | 128.5 | 358.5 | 7 |
| PostgreSQL change | 412 | 30.5 | 26 | 90 | 569.5 | 8 |
| Both changes | 637.5 | 55 | 59.5 | 135 | 331 | 7 |

Each stage passed all six form, frame and shadow DOM checks, all six 64 KiB transfers in both directions by SHA-256, all six two-step playbook replays with correct output and no fallback, and all six concurrent attachments to two distinct workers. Times are medians except for one idle check per stage. Cookies and local storage survived a ten-second disconnect on the same worker in all three stages.

These checks cannot establish fresh-worker provisioning, saved-profile restoration on a new worker, model-driven task success, billing or relative cloud ranking. Local diagnostic data lives in the ignored `bench/hosts/runs/oya-local-pg-20261215/measurements.json` beside the verified WebArena run directories.

## Browser frame ID translation

The local browser now checks whether a protocol payload contains the frame ID before copying it. When the ID occurs, the browser translates complete keys and string values without changing quoted fragments of page text. The same authorization, command admission and cleanup paths run on both builds.

### Where the click time went

In a separate instrumented task 344 pass, opening Marketing took 88 ms, clicking All Reviews took 891 ms and reading the count took 172 ms. The following times start at the All Reviews click.

| Observation | Elapsed |
| --- | ---: |
| First mouse command reached the gateway | 347 ms |
| Navigation request seen by the runner | 367 ms |
| Fixture fetch finished | 782 ms |
| Frame navigated | 822 ms |
| Click returned | 891 ms |

Before input, four calls in the browser took 103, 22, 25 and 27 ms. Two gaps between calls were about 20 and 100 ms. This interval includes Playwright checking whether it can click. The trace cannot attribute the entire interval to those checks. The first mouse command itself took about 1.3 ms inside the browser. The fixture fetch lasted 415 ms. Across 27 gateway commands starting during the click, median admission took 0.89 ms. Calls overlap, so adding their durations overstates wall time.

### Isolated CPU cost

The following medians are microseconds per request and echoed reply through the browser's command handler on Node 26.15. A simulated tab returned the parameters without processing them. Each payload had two warmup rounds and twelve measured rounds with alternating build order. The changed code was faster in all twelve rounds for each payload.

| Payload | Original µs | Changed µs |
| --- | ---: | ---: |
| Small command | 5.514 | 1.748 |
| Nested IDs requiring translation | 9.659 | 3.662 |
| 64 KiB encoded as base64 | 257.801 | 1.244 |
| Unicode text | 136.464 | 1.371 |

The 64 KiB result saves about 0.26 ms for the simulated round trip. It excludes transport, browser execution and storage.

### Matched script and local checks

Both browsers were built from Oya commit `55deac48` with the same build tools and engine. The second added only the frame translation change. Both used the same PostgreSQL 16.16 control plane with the admission and relay changes above. Each ran six task 344 attempts in order with seed 42, the [corrected fixture setup](browser-use-targets.md#first-page-investigation-on-local-postgresql-16), a borrowed browser and no model. Tracing was off. The official grader passed all twelve attempts. None reported cleanup failures.

| Browser | Attach ms | Dashboard ms | Script ms | Command p50 ms | Command p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 59.5 | 2,897 | 1,300 | 4.070 | 8.864 |
| Changed | 70 | 2,894.5 | 1,318 | 4.771 | 38.999 |

The command columns use all 120 sequential samples per version and nearest-rank p95. The median of the six rounded per-trial values was 4 ms before and 4.5 ms after. In changed trial four, attachment took 557 ms and nine of 20 commands exceeded 20 ms. The slowest took 133 ms. The browser, server and database containers showed no CPU throttling or out-of-memory events. The cause remains unknown. The original schedule overlapped some local builds and tests, and its last dashboard took 6,212 ms. Both schedules include all observations. These results do not show an end-to-end speedup.

After each schedule, six separate local checks exercised a form, an iframe, a shadow root and a 64 KiB file in both directions. All twelve passed every interaction and SHA-256 comparison. Median upload changed from 44 to 31 ms and download from 49.5 to 31.5 ms. After 60 seconds idle, the first response took 12 ms before and 8 ms after, one observation per build. These separate samples do not control for host load.

### Restarted comparison

A second check ran the intercepted test page in four blocks, with a fresh Oya browser container each time. The order was original, changed, changed, original. Each block included six attachments, 120 sequential commands and six transfers in each direction. All 24 sessions passed form, iframe, shadow DOM and both file integrity checks. None reported cleanup errors.

| Browser | Command p50 ms | Command p95 ms | Upload ms | Download ms |
| --- | ---: | ---: | ---: | ---: |
| Original | 5.603 | 20.145 | 36 | 30 |
| Changed | 5.084 | 7.207 | 34 | 30 |

The first original block had a command p95 of 35.657 ms. The last original block measured 6.793 ms. Both versions had occasional slow commands across the experiments. The direction of the command result changed between workloads, and the initial download gain disappeared. Investigate the slow commands under steady load before deployment. No provider ranking changed.

Private evidence under `bench/hosts/runs/` includes trace `20261215T233146222533Z`, original schedule `20261215T233300547518Z`, changed schedule `20261215T233915685524Z` and `oya-local-path-20261215/` with the timing logs, patch, checksums and calculation script. An initial attempt to start the restarted comparison referenced a renamed script and exited before taking a sample.
