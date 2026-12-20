<!-- A diagnostic reading of the published persistence study and its reproduction plan. -->
# Testing a browser profile after the original session closes

[View results](https://browserwars.ai/#persistence) · [CSV](../../data/measurements.csv) · [Definitions](../../data/studies.json)

All six hosts recovered both a cookie and a local storage entry after releasing and reopening a browser on December 20, 2026. That result depends on the ten-second interval between sessions.

## The two-session test

1. Create a temporary provider profile and open a controlled HTTPS page. Store a synthetic persistent cookie and a marker in local storage.
2. Release the browser and allow ten seconds for the provider to save the profile.
3. Start a new session against that profile, return to the same origin and check both values.

Anchor Browser, Browser Use, Browserbase, Kernel, Oya and Steel each scored 2/2. A cookie alone would tell us little about an application that keeps its workspace selection in local storage. Testing both makes that difference visible.

## Choosing a save interval

A job that hands a profile to another worker immediately could observe different results. To test that workflow, repeat the experiment with separately recorded delays and fresh profiles. Keep the origin constant and clean up each profile after inspection.

The published result is one pair of sessions per host. It cannot establish the shortest safe delay, the retention period or whether a third-party authentication service would accept a restored session.

## Preview the protocol

From the repository root, run this offline plan with [uv installed](../../bench/hosts/README.md). It creates no browser sessions.

```sh
make bench ARGS="--study persistence"
```

Oya Browser publishes BrowserWars and participates in the comparison. See [all eight studies](../../README.md#choose-a-study) and the [methodology](../../bench/hosts/METHOD.md).
