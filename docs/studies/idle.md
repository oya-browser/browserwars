<!-- A diagnostic reading of the published idle study and its reproduction plan. -->
# Timing the first browser command after one quiet minute

[View results](https://browserwars.ai/#idle) · [CSV](../../data/measurements.csv) · [Definitions](../../data/studies.json)

Every browser responded to a single evaluation after 60 seconds without commands on December 16, 2026. The CDP connection stayed attached throughout the wait. The clock for the following table starts when the runner sends the evaluation.

| Host | First response (ms) |
| --- | ---: |
| Anchor Browser | 20 |
| Browser Use | 21 |
| Browserbase | 75 |
| Kernel | 32 |
| Oya (December 20, v1.0.398) | 41 |
| Steel | 40 |

Oya’s row is from a rerun of Oya alone on December 20, 2026 on v1.0.398. The other hosts were not run again.

## What this means for an agent

An agent may leave a browser open while a human checks a proposed action or a model processes a large document. The first response measures a small part of the delay the agent experiences when it resumes work. It includes command transport and browser execution.

A one-millisecond gap between Anchor Browser and Browser Use in a single observation tells us little about repeatability. Network paths and provider regions were unverified. A useful follow-up would measure each session immediately before the pause as well as after it and compare the paired differences across repeated trials.

This test leaves the connection open. Use the [persistence study](persistence.md) for the distinct case where a browser is released and a new session reopens a saved profile.

## Preview the protocol

From the repository root, run this offline plan with [uv installed](../../bench/hosts/README.md). It creates no browser sessions.

```sh
make bench ARGS="--study idle"
```

Oya Browser publishes BrowserWars and participates in the comparison. See [all eight studies](../../README.md#choose-a-study) and the [methodology](../../bench/hosts/METHOD.md).
