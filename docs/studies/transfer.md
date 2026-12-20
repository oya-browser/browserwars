<!-- A diagnostic reading of the published transfer study and its reproduction plan. -->
# Measuring a verified 64 KiB file round trip over CDP

[View results](https://browserwars.ai/#transfer) · [CSV](../../data/measurements.csv) · [Definitions](../../data/studies.json)

All six browsers received and returned the same payload intact on December 20, 2026. The runner compared a SHA-256 digest in each direction. It recorded transfer times separately so that a fast upload could not mask a slow return.

| Host | Upload (ms) | Read back (ms) |
| --- | ---: | ---: |
| Anchor Browser | 245 | 145 |
| Browser Use | 231 | 139 |
| Browserbase | 376 | 247 |
| Kernel | 390 | 228 |
| Oya | 413 | 281 |
| Steel | 354 | 234 |

The runner was a Google Cloud VM in us-central1, the region Oya’s cloud runs in. The other hosts’ regions are unverified.

## Reading the timings

The test moves a 65,536-byte in-memory payload through the Chrome DevTools Protocol. Serialization, protocol overhead and the route between the runner and each browser all contribute. The upload took longer than the return on every host. Browser Use recorded the shortest time in each direction.

Dividing 64 KiB by these times would mix fixed request overhead with byte throughput. A throughput experiment would need multiple payload sizes and repeated measurements from the same region. A download-manager or provider file API test would also require a separate protocol.

The observations cover one transfer per host with unverified provider regions. They describe this payload and connection path.

## Preview the protocol

From the repository root, run this offline plan with [uv installed](../../bench/hosts/README.md). It creates no browser sessions.

```sh
make bench ARGS="--study transfer"
```

Oya Browser publishes BrowserWars and participates in the comparison. See [all eight studies](../../README.md#choose-a-study) and the [methodology](../../bench/hosts/METHOD.md).
