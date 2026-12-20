<!-- Setup reference for researchers: credentials, test site options, optional integrations and cleanup. -->
# Setting up BrowserWars

This guide describes every setup option for the BrowserWars benchmark. For the shortest path, see [Getting started](README.md#getting-started). Use this guide when you want to change the test site, add the optional integrations, or clean up after an interrupted run.

**Topics**

- [Installing the benchmark](#installing-the-benchmark)
- [Configuring credentials](#configuring-credentials)
- [Choosing a test site](#choosing-a-test-site)
- [Setting the time zone and Region](#setting-the-time-zone-and-region)
- [Running from a cloud VM](#running-from-a-cloud-vm)
- [Installing the optional integrations](#installing-the-optional-integrations)
- [Running the unit tests](#running-the-unit-tests)
- [Cleaning up](#cleaning-up)

## Installing the benchmark

`make bench` installs everything that the default study needs. It runs the following steps for you, from `bench/hosts`:

1. Creates `.env` from `.env.example` if you do not have one. The file is created with owner-only permissions and an existing file is never overwritten.
2. Installs Python 3.12 and the dependencies pinned in `uv.lock`.
3. Passes `ARGS` to the CLI, `run.py`.

**To install and run the steps yourself**

```sh
cd bench/hosts
uv sync --frozen
(umask 077 && cp -n .env.example .env)
uv run --frozen python run.py --list
uv run --frozen python run.py --dry-run
```

The last two commands work offline after installation. The plan shows the exact order, the task IDs, the names of any missing settings, and the number of trials.

> **Note**
> The plan confirms that a key is present. It does not confirm that the account is eligible, has credit, can reach the network, or runs a matching browser version. Those are checked only during a live run.

## Configuring credentials

Edit `bench/hosts/.env` in a private editor. The runner reads only this file, with variable interpolation turned off. Put quotation marks around a value that contains spaces or comment characters.

| Participant | Required settings |
| --- | --- |
| Gemini | `GEMINI_API_KEY`, and one `GEMINI_MODEL` that is available to your account |
| Oya Browser cloud | `OYA_API_KEY` |
| Browser Use Cloud | `BROWSER_USE_API_KEY` |
| Browserbase | `BROWSERBASE_API_KEY`, `BROWSERBASE_PROJECT_ID` |
| Steel | `STEEL_API_KEY` |
| Kernel | `KERNEL_API_KEY` |
| Anchor Browser | `ANCHORBROWSER_API_KEY` |

Only the providers that you select need keys. The provider IDs are `oya`, `browser-use`, `browserbase`, `steel`, `kernel` and `anchor`.

**Recommendations**

- Use dedicated test accounts with fresh sessions, no saved profiles, no extensions, and comparable service tiers.
- Set a spending limit on every account.
- Keep `.env` private. Git ignores it, the virtual environment and the generated runs. Share the blank template, never a populated file.
- Do not turn on verbose SDK or Playwright debugging. It can print connection details.

**Where your keys go**

- Your Gemini key goes to Google.
- Each provider key goes to that provider.
- Nothing from `.env` is sent to the test site.
- In the native study, the runner requests the same Gemini model for navigation and uses your Gemini key for the shared final answer extraction. For Oya, the key is sent to the Oya service in a request header for that run. For Browser Use and Browserbase, it stays on your machine and is passed to their open-source libraries. Anchor receives the requested model name and bills navigation through your Anchor account. It never receives your Gemini key.

The runner sends synthetic page observations and actions to Google and gives each browser access to the synthetic site.

## Choosing a test site

The benchmark supports three ways to provide the WebArena Verified shopping_admin site. Keep the results from each one separate, because the network path differs.

| Option | When to use it | What you need |
| --- | --- | --- |
| [Hosted site](#using-the-hosted-site-default) (default) | Most studies | Nothing extra |
| [Your own copy in Docker](#running-your-own-copy-in-docker) | You want full isolation or the shared site is busy | Docker with Linux amd64 container support |
| [Your own HTTPS deployment](#using-your-own-https-deployment) | You already run a dedicated instance | An access-restricted instance and, for mutable data, a reset hook |

### Using the hosted site (default)

The template selects the shared site with these three settings. Keep them together, and leave the legacy login and reset fields empty.

```dotenv
WEBARENA_MODE=hosted
WEBARENA_URL=https://webarena.oyabrowser.com
WEBARENA_IMAGE=sha256:d0531dd27ed98d0c459ff9e88118bf2ed8b660b0ed99c38837db46c065a5be13
```

The runner reserves the site through its trial-control service. The service resets Magento and returns a temporary cookie key for one private browser context at a time. Each browser navigates to the real HTTPS dashboard directly, including the initial sign-in. Only requests to other origins match a Playwright abort rule; Playwright never fetches or fulfills a site response.

Before each trial the runner checks the reported image digest, that anonymous access is denied, and that the dashboard loads over HTTPS. It stops on a setup failure. A dry run checks configuration only.

> **Note**
> One trial uses the site at a time. The runner waits up to 30 minutes for its turn and starts no browser while it waits. If the wait runs out, or the site's lease ends during a trial, the study stops and keeps what it recorded. Results include Cloudflare and tunnel latency.

For how the deployment is run, see [Hosted WebArena deployment](../../infra/webarena/README.md).

### Running your own copy in Docker

**To use a local copy of the site**

1. In `.env`, leave `WEBARENA_MODE`, `WEBARENA_URL` and `WEBARENA_IMAGE` blank, along with the other WebArena and Region fields.
2. Make sure that Docker is running on the machine that runs the CLI. Use a local Docker socket or named pipe. For a remote worker, run the CLI on that worker.
3. Start the study as usual.

On a live run the CLI does the following:

- **Downloads the image on first use.** The image is pinned by digest in `constants.py`. Allow several GB of disk space and time for the first pull. Apple Silicon needs amd64 emulation.
- **Creates a fresh container before every paid attempt.** It initializes Magento with the public synthetic sign-in and verifies the dashboard. Setup time is recorded separately and is excluded from browser startup. A failed check stops the study before a session is created.
- **Isolates the trial.** Docker gives the trial a dedicated network and binds the application to a random loopback port. The controller routes only the synthetic `http://webarena.test` site over the existing CDP connection. You do not need a DNS record, a public tunnel, a server login or an exposed control port.
- **Removes its own resources.** On exit from each attempt it removes its container, anonymous volumes and trial network. The image stays cached.

> **Note**
> With this option, page traffic travels over the CDP connection through the runner. Provider-to-runner latency and relay overhead are included in the timings. To keep redirected pages inside the relay, the runner converts same-site document redirects to immediate page navigations.

### Using your own HTTPS deployment

**To use an existing instance**

1. Set all three of the following in `.env`. Partial settings block the launch.
   - `WEBARENA_URL`: the bare HTTPS origin.
   - `WEBARENA_ADMIN_LOGIN`: the synthetic user name and password, separated by a colon.
   - `WEBARENA_IMAGE`: the deployed sha256 digest.
2. Make sure that the instance is a dedicated, access-restricted shopping_admin instance with the v1.2.3 task data, reachable by the runner and by every selected provider.

> **Warning**
> Never point the benchmark at a real store. Use immutable task data or the reset hook that follows. Without the hook, this tool never resets the external database.

**To reset a mutable deployment before each attempt**

- Set `WEBARENA_RESET_URL` and `WEBARENA_RESET_TOKEN` for your own private HTTPS hook on a separate host name. This interface is specific to BrowserWars.

For each attempt the hook receives a bearer-authenticated POST with `{"image":"sha256:…"}`. It must restore the dedicated fixture, wait for readiness, and return HTTP 200 with `{"ready":true,"image":"sha256:…"}` and the identical digest within 180 seconds. A failure stops the study before a session is created. Never expose the Docker socket or WebArena's management port.

## Setting the time zone and Region

**Time zone.** By default every browser requests UTC. If your chosen cloud persona requires Pacific time, set `BENCH_TIMEZONE=America/Los_Angeles` for all participants. The runner records the time zone, checks it and `en-US` in every hosted page, and rejects mismatches before timing starts. Keep UTC and Pacific results separate.

**Region.** Region is optional. Where a browser is hosted depends on your provider account settings. The runner records unknown placement as diagnostic and still saves the measurements. If you independently confirm the same Region for every provider, add `BENCH_REGION=us-east`, substituting your verified value. This records your declaration. It cannot set or verify where a provider places a browser.

**Runner location.** The same-script study prints where the runner sits, because its round-trip and script times depend mostly on that distance. Set `BENCH_RUNNER_REGION` to a short label of lowercase letters, digits and hyphens, for example `us-east`. The value is stored in the plan in plain text and printed as declared, not verified.

## Running from a cloud VM

The published results were run from a cloud VM, so that a home network and a laptop add nothing to the timings. Anyone can start the same runner.

**To start the runner used for the published results**

1. Create a Google Cloud `e2-standard-4` VM with Ubuntu 24.04 and a 40 GB disk in `us-central1`.
2. Install git, curl, make, `libatomic1` (Playwright's driver needs it), [uv](https://docs.astral.sh/uv/) and Node.js 24.
3. Copy the repository to the VM, then follow [Installing the benchmark](#installing-the-benchmark) and [Installing the optional integrations](#installing-the-optional-integrations).
4. Copy your `.env` over SSH, set its permissions to owner-only and add `BENCH_RUNNER_REGION=gcp-us-central1`.
5. Run each study inside `tmux`, so that a dropped connection does not stop it.
6. Copy `bench/hosts/runs` back, then delete the VM. Deleting it removes the copy of your keys.

> **Note**
> Oya's cloud runs in `us-central1`. A runner there may favor Oya's timings over hosts whose browsers run elsewhere. Choose another Region to test that, and keep the results from each Region separate.

## Installing the optional integrations

The reuse and native replay studies use two integrations that stay outside the shared Python environment.

**To install them**

```sh
make bench-extras
```

This command requires Node.js 22 or later, npm and Git. It runs the following from `bench/hosts`:

| Integration | Used for | Command that runs |
| --- | --- | --- |
| Stagehand 3.7.5 | Browserbase arms | `npm ci --ignore-scripts` |
| workflow-use, pinned to one upstream commit | Browser Use arms | `sh install-workflow.sh` |

> **Note**
> The Browser Use lock might need a Rust toolchain and OpenSSL development libraries on platforms where no prebuilt wheel exists.

A missing integration is marked unavailable in the plan and skips only that provider's arm. "Ready" in the plan means that the local runtime is installed. Live access is checked only during a run.

## Running the unit tests

The unit tests are offline. They use synthetic data and mocked SDK sessions, and they never read your keys or start a paid session.

```sh
cd bench/hosts
uv run --frozen python -m unittest discover -s tests
```

From the repository root, `make check` runs these tests together with the rest of the project's checks.

## Cleaning up

A normal run releases every session and removes every resource that it created. Clean up by hand only after a hard kill or a cleanup error.

**To release provider sessions**

- If provisioning, cleanup or an interruption leaves session ownership uncertain, open the provider's dashboard and release any session that is still running. Do this before you start a new study.

**To review an interrupted run**

- Look for `pending.json` in the run directory. It can contain completed arms for the last block. A `finalized` value of `false` means that artifact cleanup is uncertain. Review the file privately alongside the provider dashboard. It can overlap the last lines of the append-only log and is never added to verified totals.

**To remove leftover Docker resources**

1. List leftover containers.

   ```sh
   docker ps -a --filter label=browserwars.trial
   ```

2. Check the trial name, and remove only your abandoned container.

   ```sh
   docker rm -fv CONTAINER_ID
   ```

3. List leftover networks and remove the matching one.

   ```sh
   docker network ls --filter label=browserwars.trial
   docker network rm NETWORK_ID
   ```

The hosted site needs no cleanup. If a runner is killed, the site frees itself within about 7 minutes.
