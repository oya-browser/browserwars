# Hosted WebArena

[Open the Magento admin dashboard](https://webarena.oyabrowser.com/admin) in a private window when no benchmark trial is active. Strangers administer this site between your visits, so treat every page as untrusted and never open it in a browser profile signed in to other oyabrowser.com services. Use the username `arena` and the password the operator generated with `setup.sh`. The public synthetic Magento login cannot open this gateway. The hostname resolves through Cloudflare. 

## Deployment

Run from this directory on a dedicated Docker host with Docker Compose, Bash, Python 3, and authorization for the oyabrowser.com zone. The named tunnel and DNS record belong to the operator. Do not register another copy for the same hostname. A deployment elsewhere requires its own hostname, tunnel, configuration and tests.

```sh
./setup.sh
./arena.sh up -d
./arena.sh ps
node --test gateway.test.mjs
```

The setup command prompts for Cloudflare authentication when required. The connector mounts only the tunnel identity and hostname configuration. The account authorization remains in `.private/cloud` on the host. Keep the entire `.private` directory out of version control and backups intended for sharing. Recreating container images alone does not replace the tunnel credentials.

Only the connector has outbound internet access. The gateway accepts traffic for the configured HTTPS host and the test application's paths. It forwards only to Magento port 80. No ports are published. The administration API, database and Docker socket remain private. A trial reset is reachable only through the lease rules below. Use synthetic data exclusively.

## Trials and recovery

The [benchmark](../../bench/hosts/README.md) runs anywhere: a laptop, a CI job, another cloud. Before each provider the runner asks the trial-control service at `/trial/acquire` for the site's one lease. Control replaces the Magento pod and, once the new pod is ready, gives the runner a short-lived browser cookie key and the image digest the node resolved. The runner then checks the digest, anonymous denial and a real dashboard before any paid session starts. Remote browsers load the application themselves with that cookie. The runner releases the lease after the browser session has closed. Manual access pauses during a trial and manual edits are lost at the next reset.

| Request | Answer |
| --- | --- |
| `POST /trial/acquire` `{}` | `201 {"secret"}`, or `409` with `Retry-After` while a trial holds the site |
| `POST /trial/status` `{"secret"}` | `200 {"ready": false}`, then `{"ready": true, "key", "image"}` |
| `POST /trial/release` `{"secret"}` | `204` |

- **Nobody needs an account.** Anyone can take a trial, so anyone can also occupy the site repeatedly. Add a Cloudflare rate limit on `/trial/acquire` (a waiting runner asks every 10 seconds and treats a 429 as busy), and scale `deployment/stack` to zero to close the site.
- **The cookie key cannot control the lease.** Status and release need the separate secret, of which the lease file holds only a hash. No request extends a lease.
- **Resets are at least a minute apart.** A runner that asks sooner is told the site is in use and waits.
- **A killed runner frees the site.** A lease lasts 410 seconds and then simply stops counting. Confirm that any interrupted provider session was released at the provider.
- **A restart of the `stack` pod ends the running trial.** Its browser is refused with the gateway's `x-bw-trial` marker and the attempt is excluded. Roll out only while the site is idle.

## Running it as pods

`k8s/stack.yaml` runs the deployment in its own `browserwars-webarena` namespace. Magento runs alone in one pod. The gateway, the tunnel connector and trial control share a second pod. Only the control container holds a cluster token, and that token can list and delete pods in this namespace and nothing else.

```sh
kubectl create namespace browserwars-webarena
kubectl -n browserwars-webarena create configmap gateway --from-file=gateway.mjs --from-file=control.mjs \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n browserwars-webarena create secret generic operator --from-file=password=.private/auth/password
kubectl apply -f k8s/stack.yaml
# At cutover only, after `./arena.sh down` on the old host: one tunnel, one connector.
kubectl -n browserwars-webarena create secret generic edge \
  --from-file=.private/edge/tunnel.json --from-file=.private/edge/config.yml
kubectl -n browserwars-webarena rollout restart deployment/stack
```

Every lease holder is an administrator of that Magento. The `site-isolated` policy stops the pod from reaching anything, but only where the cluster enforces network policies. Check before opening the site: from the Magento pod, a connection to another namespace, to `169.254.169.254` and to the internet must all fail.

`compose.yaml` still serves the site from one Docker host for manual use. It has no trial control, so it cannot run benchmark trials.
