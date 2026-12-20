// The lease rules with a fake cluster, clock and store: no socket, no token, no real pod.
import assert from 'node:assert/strict';
import test from 'node:test';
import { mkdtempSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { answer, createControl, fileStore, LEASE_MS, podFacts, RESET_FLOOR_MS } from './control.mjs';

const OLD = { name: 'site-old', uid: 'old', deleting: false, ready: true, image: 'sha256:pinned' };
const NEW = { name: 'site-new', uid: 'new', deleting: false, ready: true, image: 'sha256:pinned' };

/** A control service whose time, pods and failures the test moves by hand. */
function fixture() {
  const state = { time: 1000, pods: [OLD], removed: [], lease: null, fail: false, count: 0 };
  const store = { read: () => state.lease, write: (lease) => (state.lease = lease), clear: () => (state.lease = null) };
  const cluster = {
    pods: async () => (state.fail ? Promise.reject(Error('down')) : state.pods),
    remove: async (name) => state.removed.push(name),
  };
  const random = () => String(++state.count).padStart(64, 'a');
  return { state, control: createControl({ store, cluster, now: () => state.time, random }) };
}
const secretOf = (reply) => JSON.parse(reply.body).secret;

test('one lease at a time, and a busy answer never resets the site', async () => {
  const { state, control } = fixture();
  const [first, second] = await Promise.all([control.acquire(), control.acquire()]);
  assert.deepEqual([first.status, second.status].sort(), [201, 409]);
  assert.deepEqual(state.removed, ['site-old']);
  const busy = await control.acquire();
  assert.equal(busy.status, 409);
  assert.equal(busy.headers['retry-after'], '10');
  assert.deepEqual(state.removed, ['site-old']);
});

test('the browser key is withheld until one new pod is ready', async () => {
  const { state, control } = fixture();
  const secret = secretOf(await control.acquire());
  const waiting = [[OLD], [OLD, NEW], [{ ...NEW, ready: false }], [{ ...NEW, deleting: true }], []];
  for (const pods of waiting) {
    state.pods = pods;
    assert.deepEqual(JSON.parse((await control.status({ secret })).body), { ready: false });
  }
  state.pods = [NEW];
  assert.deepEqual(JSON.parse((await control.status({ secret })).body), {
    ready: true,
    key: state.lease.key,
    image: 'sha256:pinned',
  });
});

test('the browser key has no control power', async () => {
  const { state, control } = fixture();
  await control.acquire();
  const until = state.lease.until;
  for (const secret of [state.lease.key, state.lease.release, '', undefined, 7, 'b'.repeat(64)]) {
    assert.equal((await control.status({ secret })).status, 403);
    assert.equal((await control.release({ secret })).status, 403);
  }
  assert.equal(state.lease.until, until);
});

test('release frees the site at once and expiry frees it with no one acting', async () => {
  const { state, control } = fixture();
  const secret = secretOf(await control.acquire());
  assert.equal((await control.release({ secret })).status, 204);
  assert.equal((await control.acquire()).status, 409);
  state.time += RESET_FLOOR_MS;
  const held = secretOf(await control.acquire());
  state.time += LEASE_MS - 1;
  assert.equal((await control.status({ secret: held })).status, 200);
  assert.equal((await control.acquire()).status, 409);
  state.time += 1;
  assert.equal((await control.status({ secret: held })).status, 403);
  assert.equal((await control.release({ secret: held })).status, 403);
  assert.equal((await control.acquire()).status, 201);
});

test('a cluster failure leaves no lease behind', async () => {
  const { state, control } = fixture();
  state.fail = true;
  assert.equal((await control.acquire()).status, 503);
  assert.equal(state.lease, null);
  state.fail = false;
  state.time += RESET_FLOOR_MS;
  const secret = secretOf(await control.acquire());
  state.fail = true;
  assert.equal((await control.status({ secret })).status, 503);
});

test('the reported image is the digest the node resolved', () => {
  const item = {
    metadata: { name: 'site-1', uid: 'u', deletionTimestamp: '2026-01-01T00:00:00Z' },
    status: {
      conditions: [{ type: 'Ready', status: 'True' }],
      containerStatuses: [{ imageID: 'docker.io/am1n3e/site@sha256:abc' }],
    },
  };
  assert.deepEqual(podFacts(item), { name: 'site-1', uid: 'u', deleting: true, ready: true, image: 'sha256:abc' });
  assert.equal(podFacts({ metadata: { name: 'n', uid: 'u' } }).image, '');
});

/** A request as the HTTP server hands it over, with an optional body. */
function request(method, url, type, text) {
  const listeners = {};
  const req = { method, url, headers: type ? { 'content-type': type } : {}, on: (name, fn) => (listeners[name] = fn) };
  queueMicrotask(() => {
    if (text !== undefined) listeners.data?.(Buffer.from(text));
    listeners.end?.();
  });
  return req;
}

test('only a small JSON object posted to a known route reaches the lease rules', async () => {
  const { control } = fixture();
  const opened = await answer(control, request('GET', '/trial/acquire'));
  assert.equal(opened.status, 405);
  assert.equal(opened.headers.allow, 'POST');
  assert.equal((await answer(control, request('POST', '/trial/other', 'application/json', '{}'))).status, 404);
  const bad = [['text/plain', '{}'], ['application/json', '{'], ['application/json', '[]'], ['application/json', '"x"']];
  for (const [type, text] of bad) assert.equal((await answer(control, request('POST', '/trial/acquire', type, text))).status, 400);
  const large = JSON.stringify({ secret: 'a'.repeat(2000) });
  assert.equal((await answer(control, request('POST', '/trial/status', 'application/json', large))).status, 400);
  assert.equal((await answer(control, request('POST', '/trial/acquire', 'application/json', '{}'))).status, 201);
});

test('the lease file is private, replaced whole, and unreadable shapes count as no lease', () => {
  const path = join(mkdtempSync(join(tmpdir(), 'bw-control-')), 'trial.json');
  const store = fileStore(path);
  assert.equal(store.read(), null);
  const lease = { key: 'k', until: 5, release: 'r', replaced: [] };
  store.write(lease);
  assert.deepEqual(JSON.parse(readFileSync(path, 'utf8')), lease);
  assert.equal(statSync(path).mode & 0o777, 0o600);
  for (const broken of ['{', '{"until":"5","replaced":[]}', '{"until":5}', 'null']) {
    writeFileSync(path, broken);
    assert.equal(store.read(), null);
  }
  store.clear();
  store.clear();
  assert.equal(store.read(), null);
});
