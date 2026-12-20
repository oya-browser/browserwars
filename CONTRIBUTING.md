<!-- A reproducible development and review path for outside contributors. -->
# Contributing to BrowserWars

Thank you for your interest in contributing. Bug reports, corrections to a measurement, new studies and documentation fixes are all welcome. Please read this guide before opening an issue or a pull request.

## Reporting bugs and requesting features

Use the [issue tracker](https://github.com/oya-browser/browserwars/issues). Check existing open and recently closed issues first. A useful report includes the following.

- A reproducible test case or series of steps, using synthetic data
- The revision you used and any local modifications
- For a published number, the study, host and metric
- Anything unusual about your environment

## Contributing through pull requests

Before sending a pull request, confirm the following.

1. You are working against the latest `main` branch.
2. No open or recently merged pull request already addresses the problem.
3. You have opened an issue to discuss any significant work, such as a new study or host.

To send a pull request:

1. Fork the repository and start a branch from `main`.
2. Keep the change focused on one thing. Reformatting unrelated code makes it hard to review.
3. Run the checks below and make sure they pass.
4. Write a clear commit message, then open the pull request with the reason, the observed behavior, a test and any limitations.
5. Disclose a relationship to a measured provider.
6. Respond to automated check failures and review comments.

## Set up the checks

Use Git, Make, Bun, Node.js 22 and uv. From the repository root, run the following commands.

```sh
(cd frontend && bun install --frozen-lockfile)
(cd backend && bun install --frozen-lockfile)
(cd bench/hosts && uv sync --frozen --python 3.12)
make check
```

The tests use local fixtures. Some provenance checks skip when private evidence is absent. Do not request a maintainer’s raw evidence or use live keys to satisfy a test. To inspect the report, run `make dev`.

## Propose measurements

1. Describe the workload, sample size, provider scope, software versions and exclusions before comparing results. See the [method](bench/hosts/METHOD.md).
2. Keep raw runs, cookies, URLs containing credentials and private logs outside version control. Use fictitious data in test fixtures.
3. Update the [published summaries](frontend/app/results/) and associated tests. Keep unmeasured cells distinct from zeroes and use the original denominator for each metric.
4. Run `make dataset`, inspect the resulting column values and update the corresponding [technical article](docs/studies/). Run `make check` again.

Pull requests run checks with read-only repository access. Publishing a release and deploying production are maintainer operations.

## Code of conduct

This project has adopted the [Contributor Covenant](CODE_OF_CONDUCT.md). By taking part you agree to follow it.

## Security issue notifications

Report security concerns [privately](SECURITY.md). Do not open a public issue.

## Licensing

See the [LICENSE](LICENSE) and [NOTICE](NOTICE) files. Contributions are accepted under the Apache License 2.0, and you confirm this when you open a pull request.
