// Hand out the one trial lease. Acquiring replaces the fixture pod, and the browser key is
// released only once a new pod is ready, so no runner can ever be let into the previous trial's data.
import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import { readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { request } from 'node:https';
import { pathToFileURL } from 'node:url';

const PORT = 8081;
/** Reset, startup, solving and release budgets of one attempt. The runner's LEASE_SECONDS must match. */
export const LEASE_MS = 410_000;
const RETRY_AFTER_S = 10;
/** The least time between two resets. Without it, acquire then release would delete pods as fast as anyone could ask. */
export const RESET_FLOOR_MS = 60_000;
const MAX_BODY_BYTES = 1024;
const CLUSTER_TIMEOUT_MS = 10_000;
const OK_BELOW = 300;
const GONE = 404;
const OWNER_ONLY = 0o600;
const LEASE_FILE = '/auth/trial.json';
const ACCOUNT = '/var/run/secrets/kubernetes.io/serviceaccount/';
const SECRET = /^[a-f0-9]{64}$/;
const TEXT = { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'no-store' };
const HUMAN = 'BrowserWars trial control. For the benchmark runner only. POST required.';

const digest = (value) => createHash('sha256').update(value).digest('hex');
const text = (status, body, headers = {}) => ({ status, body, headers: { ...TEXT, ...headers } });
const json = (status, value) =>
  ({ status, body: JSON.stringify(value), headers: { ...TEXT, 'content-type': 'application/json' } });
const UNAVAILABLE = text(503, 'Unavailable.');
const FORBIDDEN = text(403, 'Forbidden.');

/** The runner's secret proves ownership. The stored hash lets the gateway read the file without holding it. */
function holds(lease, secret, now) {
  if (!lease || now >= lease.until || typeof secret !== 'string' || !SECRET.test(secret)) return false;
  return timingSafeEqual(Buffer.from(digest(secret)), Buffer.from(String(lease.release).padEnd(64).slice(0, 64)));
}

/** Only a single new, settled pod counts: the old database must be gone before anyone is let in. */
function fresh(pods, replaced) {
  const [pod] = pods;
  return pods.length === 1 && !replaced.includes(pod.uid) && !pod.deleting && pod.ready ? pod : null;
}

/**
 * The three lease operations over injected storage, cluster and clock, so the rules are testable
 * without a socket. A failed cluster call leaves no lease behind, or a dead API would lock the site.
 */
export function createControl({ store, cluster, now = Date.now, random = () => randomBytes(32).toString('hex') }) {
  let acquiring = false;
  let resetAt = -Infinity;
  const busy = () => acquiring || now() < resetAt + RESET_FLOOR_MS || now() < (store.read()?.until ?? 0);

  async function replace() {
    const pods = await cluster.pods();
    // Counted from before the deletes, so a reset that half fails cannot be repeated at once either.
    resetAt = now();
    await Promise.all(pods.map((pod) => cluster.remove(pod.name)));
    const secret = random();
    store.write({ key: random(), until: now() + LEASE_MS, release: digest(secret), replaced: pods.map((p) => p.uid) });
    return json(201, { secret });
  }

  /** Anyone may ask. A live lease is never disturbed, whatever the caller sends. */
  async function acquire() {
    if (busy()) return text(409, 'Site in use.', { 'retry-after': String(RETRY_AFTER_S) });
    acquiring = true;
    try {
      return await replace();
    } catch {
      return UNAVAILABLE;
    } finally {
      acquiring = false;
    }
  }

  /** The browser key leaves this process only here, and only for a pod that did not serve the last trial. */
  async function status({ secret }) {
    const lease = store.read();
    if (!holds(lease, secret, now())) return FORBIDDEN;
    try {
      const pod = fresh(await cluster.pods(), lease.replaced);
      return json(200, pod ? { ready: true, key: lease.key, image: pod.image } : { ready: false });
    } catch {
      return UNAVAILABLE;
    }
  }

  /** Ending early frees the site for the next runner. The next acquire resets it. */
  async function release({ secret }) {
    if (!holds(store.read(), secret, now())) return FORBIDDEN;
    store.clear();
    return { status: 204, body: '', headers: { 'cache-control': 'no-store' } };
  }

  return { acquire, status, release };
}

/** One file, replaced atomically: the gateway reads it on every request and must never see half of one. */
export const fileStore = (path = LEASE_FILE) => ({
  read() {
    try {
      const lease = JSON.parse(readFileSync(path, 'utf8'));
      return Number.isSafeInteger(lease?.until) && Array.isArray(lease.replaced) ? lease : null;
    } catch {
      return null;
    }
  },
  write(lease) {
    writeFileSync(path + '.pending', JSON.stringify(lease), { mode: OWNER_ONLY });
    renameSync(path + '.pending', path);
  },
  clear: () => rmSync(path, { force: true }),
});

/** One bounded call to the cluster API with the pod's own rotating token. */
function cluster(method, path, gone = false) {
  const options = {
    host: process.env.KUBERNETES_SERVICE_HOST,
    port: process.env.KUBERNETES_SERVICE_PORT,
    method,
    path,
    ca: readFileSync(ACCOUNT + 'ca.crt'),
    headers: { authorization: 'Bearer ' + readFileSync(ACCOUNT + 'token', 'utf8').trim() },
    timeout: CLUSTER_TIMEOUT_MS,
  };
  return new Promise((resolve, reject) => {
    const call = request(options, (reply) => {
      const chunks = [];
      reply.on('data', (chunk) => chunks.push(chunk));
      reply.on('end', () => {
        const fine = reply.statusCode < OK_BELOW || (gone && reply.statusCode === GONE);
        fine ? resolve(Buffer.concat(chunks).toString()) : reject(Error('cluster'));
      });
      // A reply cut off mid-body ends without 'end'. Unsettled, it would hold the site busy for good.
      reply.on('close', () => reject(Error('cluster')));
    });
    call.on('timeout', () => call.destroy(Error('cluster')));
    call.on('error', reject);
    call.end();
  });
}

/** The facts about a fixture pod the lease rules need. The image is what the node resolved, not what was asked for. */
export const podFacts = (item) => ({
  name: item.metadata.name,
  uid: item.metadata.uid,
  deleting: !!item.metadata.deletionTimestamp,
  ready: (item.status?.conditions || []).some((c) => c.type === 'Ready' && c.status === 'True'),
  image: String(item.status?.containerStatuses?.[0]?.imageID || '').split('@')[1] || '',
});

/** The fixture pods of this namespace, and nothing else: the service account can do no more. */
function fixturePods() {
  const base = '/api/v1/namespaces/' + readFileSync(ACCOUNT + 'namespace', 'utf8').trim() + '/pods';
  return {
    pods: async () => JSON.parse(await cluster('GET', base + '?labelSelector=app%3Dsite')).items.map(podFacts),
    // A pod that vanished between the list and the delete is already what was wanted.
    remove: (name) => cluster('DELETE', base + '/' + encodeURIComponent(name), true),
  };
}

/** A small JSON object or nothing. Oversized and malformed bodies never reach the lease rules. */
function body(req) {
  return new Promise((resolve) => {
    let size = 0;
    const chunks = [];
    req.on('data', (chunk) => ((size += chunk.length) > MAX_BODY_BYTES ? resolve(null) : chunks.push(chunk)));
    req.on('end', () => {
      try {
        const value = JSON.parse(Buffer.concat(chunks).toString() || '{}');
        resolve(value && typeof value === 'object' && !Array.isArray(value) ? value : null);
      } catch {
        resolve(null);
      }
    });
    req.on('error', () => resolve(null));
  });
}

/** Fixed answers only: nothing a caller sent and nothing the cluster said is ever echoed. */
export async function answer(control, req) {
  const action = /^\/trial\/(acquire|status|release)$/.exec(req.url)?.[1];
  if (!action) return text(404, 'Not found.');
  if (req.method !== 'POST') return text(405, HUMAN, { allow: 'POST' });
  const sent = String(req.headers['content-type'] || '').startsWith('application/json') ? await body(req) : null;
  return sent ? control[action](sent) : text(400, 'Bad request.');
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const control = createControl({ store: fileStore(), cluster: fixturePods() });
  // Loopback only: the gateway in the same pod is the single way in.
  createServer(async (req, res) => {
    const reply = await answer(control, req).catch(() => UNAVAILABLE);
    res.writeHead(reply.status, reply.headers).end(reply.body);
  }).listen(PORT, '127.0.0.1');
}
