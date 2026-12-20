<!-- A diagnostic reading of the published compatibility study and its reproduction plan. -->
# What three browser compatibility checks cover

[View results](https://browserwars.ai/#compatibility) · [CSV](../../data/measurements.csv) · [Definitions](../../data/studies.json)

Anchor Browser, Browser Use, Browserbase, Kernel, Oya and Steel each passed three checks on December 20, 2026. The test asks whether the same Playwright client can drive three common interactions in a remote browser.

| Check | Interaction | Hosts passing |
| --- | --- | ---: |
| Form | Fill and submit a form | 6/6 |
| Nested frame | Locate a control inside a frame and interact with it | 6/6 |
| Shadow DOM | Activate a control inside a shadow tree | 6/6 |

## What a tie establishes

The runner intercepts an HTTPS request over CDP and serves a controlled document. This keeps third-party availability and page changes out of the result. It also removes many of the conditions that can make production sites hard to automate.

A failure on a real checkout page could still involve cross-origin navigation, a different shadow tree or timing after a redirect. Reproduce the individual interaction on a fixture before attributing a failure to the host. The evidence also distinguishes a negative result from an exception that prevented a check from returning.

Each host ran once without retries. The six equal scores provide no basis for a speed ranking or a claim about long-term reliability. For an example involving a different resource lifecycle, see [session persistence](persistence.md).

## Preview the protocol

From the repository root, run this offline plan with [uv installed](../../bench/hosts/README.md). It creates no browser sessions.

```sh
make bench ARGS="--study compatibility"
```

Oya Browser publishes BrowserWars and participates in the comparison. See [all eight studies](../../README.md#choose-a-study) and the [methodology](../../bench/hosts/METHOD.md).
