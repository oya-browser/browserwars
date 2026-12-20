# Infrastructure

Two Workers per environment, four in total.

```
              ┌──────────────────────────┐        ┌───────────────────────────┐
  internet ──▶│ browserwars-web-dev         │──API──▶│ browserwars-api-dev          │
              │ Next.js, built by OpenNext│ bind  │ Hono                       │
              └──────────────────────────┘        └───────────────────────────┘

              ┌──────────────────────────┐        ┌───────────────────────────┐
  internet ──▶│ browserwars-web-prod        │──API──▶│ browserwars-api-prod         │
              └──────────────────────────┘        └───────────────────────────┘
```

`API` is a service binding. The frontend calls the backend over Cloudflare's internal network, so
the backend has no public route, no CORS configuration and no second TLS hop.

## Why the API is its own Worker

A Next.js route handler is the easy place to put an endpoint. It is also only reachable by the
website: a cron trigger, a webhook, a mobile client or a partner integration cannot call it
without going through the frontend's rendering stack.

A second Worker costs almost nothing on Cloudflare and separates the two lifecycles. The API can
ship without rebuilding the site, and the site can ship without redeploying the API.

The seam is typed. `backend/src/index.ts` exports `AppType` — the type of its whole route table —
and the frontend builds its client from it. No generated SDK, no schema file, no drift: change a
route and the frontend stops compiling.

## Deploying

GitHub Actions runs `make check` on pull requests and pushes to `main`. Both Linux x64 jobs install the official
Bun binary from the npm lockfile in `infra/ci` with lifecycle scripts disabled. The runner uses the frozen Bun lockfiles,
Python 3.12 and the locked SDK environment. Checks run offline after dependency installation and never start billable browser sessions.

Only a verified push to `main` enters the serialized `production` job. Keep that GitHub environment restricted
to the `main` branch. Store `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` in its environment secrets.
Use a dedicated deployment token limited to the two production Workers, zone read and Workers route changes
for browserwars.ai. Keep personal login credentials out of CI. Production access is confined to the publish step.

1. The job builds OpenNext once and checks that the commit is still the head of `main`.
2. It records the current versions and uploads replacements. It checks the web version's private `API` binding.
3. It checks `main` again, sends all traffic to the exact API version and then the exact web version, and applies
   the web routes from `frontend/wrangler.jsonc`.
4. Both public HTTPS addresses must serve this build's ID and the benchmark sections. The Actions summary records
   the commit and old and new version IDs. A newer push waits for an active deployment to finish.

### Search discovery

After a successful production job, a separate read-only job validates the live
[sitemap](https://browserwars.ai/sitemap.xml) and public IndexNow ownership file. It sends only
`https://browserwars.ai/` to the [shared IndexNow endpoint](https://www.indexnow.org/documentation).
The section anchors, www alias, RSS feed and text files all describe the same report.
The ownership marker in `frontend/public/` is intentionally public. Keep it in sync with
`infra/indexnow.mjs` and never substitute deployment credentials.

Run `node infra/indexnow.mjs --dry-run` from the repository root to check production without submitting.
If GitHub reports a notification failure, fix the failed check and retry once with `node infra/indexnow.mjs`.
HTTP 200 confirms receipt. HTTP 202 means the key is still being validated. Neither confirms indexing.
An unavailable search service does not roll back a healthy website.

The [study index](https://browserwars.ai/llms.txt), [full report](https://browserwars.ai/llms-full.txt)
and [study feed](https://browserwars.ai/feed.xml) regenerate from the public catalogue at build time.
The index also serves at `/.well-known/llms.txt`, `/llm.txt` and `/docs.txt`.
Directory entries refer to those stable URLs and only need an initial submission.

### Recovery

On a failed promotion or public check, the job inspects current traffic and restores the previous versions,
web first. It stops for split traffic, another operator's deployment or an unresolved write after bounded status checks.
Check both Workers before changing either if traffic remains uncertain. Version rollback leaves route configuration
in place. If a route change caused the failure, revert that change on `main` to redeploy the known good routes.

After cancellation, runner loss or a recovery error, check `bunx wrangler deployments status --env prod`
inside both `frontend/` and `backend/`. Compare the active IDs with the Actions summary before changing traffic.
Restore only versions changed by the failed job. Run the web command first, verify it, then restore the API.

```sh
(cd frontend && bunx wrangler versions deploy "$PREVIOUS_WEB_ID@100%" --env prod --yes)
(cd backend && bunx wrangler versions deploy "$PREVIOUS_API_ID@100%" --env prod --yes)
```

Check both public hosts after recovery. Revert a bad commit on `main` before the next deployment.

### Optional local previews

```
infra/deploy.sh dev
```

Backend first. That order is not cosmetic: the frontend holds a service binding to the backend
Worker, and a binding to a Worker that does not exist yet fails the deploy.

```
infra/deploy.sh prod
```

The local prod command uploads preview versions without changing traffic. Only the pipeline promotes its own builds.

## Secrets

`wrangler secret put NAME --env dev` from inside `backend/` or `frontend/`. Secrets are per Worker
and per environment; there is no shared store, on purpose.
