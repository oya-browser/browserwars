---
license: apache-2.0
language:
- en
tags:
- browser-automation
- webarena
- benchmark
- agents
pretty_name: BrowserWars
configs:
- config_name: default
  data_files:
  - split: measurements
    path: measurements.csv
---
<!-- Dataset card shared by the public repository and Hugging Face. -->
# BrowserWars

[BrowserWars](https://browserwars.ai/) compares six hosted browsers across eight studies. Oya Browser publishes the benchmark and participates in it. The other hosts are Anchor Browser, Browser Use, Browserbase, Kernel and Steel.

## What is in the data

- `measurements.csv` has 228 rows, one per study, host and metric, including gaps. These are summary cells. A row does not represent an individual trial.
- `studies.json` describes the metric definitions, limitations, study dates and public evidence identifiers.
- `supplements.json` keeps the interrupted script observations and the separate Anchor automation experiment outside the rankings.

The evidence covers December 16 and 18, 2026 for the main comparisons, and December 20, 2026 for Oya’s rows in every study except Shared agent, which come from reruns of Oya alone. Earlier supplemental observations have their own dates. No raw browser sessions, credentials, private traces or third-party task collections are included.

## How to use the table

Filter by `study` and `metric`. Read `display` alongside `value` and `unit`. The numerical value is present for comparable metrics. Text-only results, unmatched timings and unavailable scores can have blank values. Read `note` for context. A measured zero is a number.

`numerator` and `denominator` preserve visible counts. For N+1, the denominator is the number of successful first runs. Only replay navigation must use zero model calls. A model still extracts the answer. Do not substitute the separate Anchor experiment for missing paired replays.

`rank` follows `direction` within a metric. Ties share a rank. A blank rank makes no comparison. `partial` flags incomplete cost estimates. `observed_from` and `observed_to` give the observation dates. `source` links to the report.

## Limits and reproduction

Each protocol has a different sample size. Some have a single observation per host. Regions were unverified. Account plans, browser versions and starting states may differ. These diagnostic observations cannot establish general provider reliability or a universal winner.

See the [technical articles](https://github.com/oya-browser/browserwars#choose-a-study) and [benchmark method](https://github.com/oya-browser/browserwars/blob/main/bench/hosts/METHOD.md). Run `make dataset` in the [source repository](https://github.com/oya-browser/browserwars) with Bun to rebuild the snapshots from the published summaries. This command starts no browser sessions.

Cite BrowserWars, the study name, observation date and the [source revision](https://github.com/oya-browser/browserwars/commits/main/) you used. The published files are available under the [Apache License 2.0](https://github.com/oya-browser/browserwars/blob/main/LICENSE).
