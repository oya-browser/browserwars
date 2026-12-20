<!-- Entry point for running the public report and planning independent benchmarks. -->
# BrowserWars

Compare browser agents and infrastructure across eight studies and six hosts. Explore how often agents complete WebArena tasks, whether a saved workflow can repeat a successful run, and how long the same Playwright script takes on different hosts.

[View the interactive report](https://browserwars.ai/) · [Download the CSV](https://raw.githubusercontent.com/oya-browser/browserwars/main/data/measurements.csv) · [Read the methodology](bench/hosts/METHOD.md)

Oya Browser publishes BrowserWars and is one of the hosts tested. The report also covers Anchor Browser, Browser Use, Browserbase, Kernel and Steel. Coverage varies by study.

## Getting started

Install [Git](https://git-scm.com/), [Make](https://www.gnu.org/software/make/), [Node.js 22](https://nodejs.org/) and [Bun](https://bun.sh/). The report requires no cloud account, API key or Docker installation.

```sh
git clone https://github.com/oya-browser/browserwars.git && make -C browserwars dev
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000). The first start installs the locked frontend dependencies. Press Ctrl+C to stop. From an existing checkout, run `make dev`.

## Architecture

```mermaid
flowchart LR
    A[Optional benchmark runner] --> B[Private trial evidence]
    B -->|Review and aggregate| C[Published study summaries]
    C --> D[Next.js report]
    C --> E[CSV and JSON dataset]
    D --> F[Local browser or Cloudflare]
```

The [frontend](frontend/) renders checked-in summaries and calculates ranks separately for each metric. Local startup reads those files without contacting a browser provider. The [Python runner](bench/hosts/) collects new evidence only when requested. Publishing measurements requires a separate review.

## Choose a study

| Question | Technical article | Results |
| --- | --- | --- |
| Which successful tasks can run again without a navigation model? | [First runs and replay](docs/studies/native.md) | [Agent results](https://browserwars.ai/#native) |
| How do setup and completion times differ with one shared agent? | [Shared agent](docs/studies/baseline.md) | [Agent timings](https://browserwars.ai/#baseline) |
| Where does time go when every host runs the same script? | [Playwright timing and cost](docs/studies/script.md) | [Script timings](https://browserwars.ai/#script) |
| Can the browser interact with frames and shadow DOM? | [Controlled compatibility](docs/studies/compatibility.md) | [Checks](https://browserwars.ai/#compatibility) |
| What survives a browser restart? | [Session persistence](docs/studies/persistence.md) | [Storage results](https://browserwars.ai/#persistence) |
| How long does a verified file transfer take? | [File transfer](docs/studies/transfer.md) | [Transfer timings](https://browserwars.ai/#transfer) |
| What happens after a minute without commands? | [Idle resume](docs/studies/idle.md) | [Response times](https://browserwars.ai/#idle) |
| Can two sessions start together? | [Concurrency](docs/studies/concurrency.md) | [Session counts](https://browserwars.ai/#concurrency) |

The [dataset guide](data/README.md) describes the schema, dates, missing observations and known limitations. Run `make dataset` to regenerate the public files from the same summaries as the report. See also the [plain-text index](https://browserwars.ai/llms.txt) and [full report](https://browserwars.ai/llms-full.txt).

## Run your own benchmark

Install [uv](https://docs.astral.sh/uv/) and run the following command from the repository root to install the locked Python environment and preview a study. The default is a dry run.

```sh
make bench
```

Review the [setup guide](bench/hosts/SETUP.md) and configure provider keys in the ignored `bench/hosts/.env` file. The [runner guide](bench/hosts/README.md) explains study options. Follow [one trial](bench/hosts/WALKTHROUGH.md) to understand the grader and evidence.

### Costs

Viewing the published results and planning a study start no billable sessions. **Live runs can incur browser, model and network charges.** Set spending limits before adding `--run`. For example, this runs one round with two providers.

```sh
make bench ARGS="--providers oya steel --tasks 41 --rounds 1 --run"
```

## Test and deploy

See [Contributing](CONTRIBUTING.md) for the complete `make check` setup and the [code of conduct](CODE_OF_CONDUCT.md). The [deployment guide](infra/README.md) covers the Cloudflare website, its private API Worker, production checks and rollback. Production deployment is restricted to the upstream repository. [Offline experiments](docs/experiments.md) are separate from the published studies.

## Clean up

Stop the server with Ctrl+C and run `make clean` from the repository root to remove generated website output. This preserves dependencies, local settings and evidence. After a live study, confirm all remote sessions and test profiles are closed. Follow the [cleanup guide](bench/hosts/SETUP.md#cleaning-up) for local environments.

## Security

Keep keys, session URLs, recordings and raw trial files private. Read the [security policy](SECURITY.md) before reporting an issue. A provider outside a study has no score. For limitations on comparing measured hosts, see [how to interpret the results](https://browserwars.ai/#method).

## License

BrowserWars is available under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for attribution. Provider names and marks belong to their respective owners.
