// Exercise promotion and partial failure against fake Workers, with no tokens, network or timers.
import assert from "node:assert/strict";
import test from "node:test";
import { publish } from "./production.mjs";

const API = "browserwars-api-prod";
const WEB = "browserwars-web-prod";
const id = n => `11111111-1111-4111-8111-11111111111${n}`;
const before = { [API]: id(1), [WEB]: id(2) };
const next = { [API]: id(3), [WEB]: id(4) };
const receipt = name => ({ type: "version-upload", worker_name: name, version_id: next[name], wrangler_environment: "prod" });

function fixture() {
  const live = { ...before }, events = [];
  return {
    live, events, note() {}, wait() {}, checkHead: () => events.push("head"),
    status: name => ({ versions: [{ version_id: live[name], percentage: 100 }] }),
    upload: name => [receipt(name)],
    view: (name, version) => ({
      id: version, resources: { bindings: [{ type: "service", name: "API", service: API }] },
    }),
    deploy(name, version) {
      live[name] = version;
      events.push(version);
    },
    routes: name => events.push(name),
    probe: domain => events.push(domain),
  };
}

test("main promotes exact API and web versions in order and verifies both public addresses", async () => {
  const f = fixture();
  await publish(f);
  assert.deepEqual(f.events, ["head", "head", next[API], next[WEB], WEB, "browserwars.ai", "www.browserwars.ai"]);
  assert.deepEqual(f.live, next);
});

test("missing, duplicate, malformed or wrong-target receipts stop before any promotion", async () => {
  const item = receipt(WEB);
  for (const records of [[], [item, item], [receipt(API)], [{ ...item, version_id: "invalid" }],
    [{ ...item, wrangler_environment: "dev" }], [{ ...item, version_id: before[WEB] }]]) {
    const f = fixture();
    f.upload = name => name === WEB ? records : [receipt(API)];
    await assert.rejects(publish(f), /Invalid version receipt/);
    assert.deepEqual(f.live, before);
  }
});

test("split traffic cannot be replaced with an ambiguous rollback target", async () => {
  const f = fixture();
  f.status = () => ({ versions: [{ version_id: before[API], percentage: 50 }] });
  await assert.rejects(publish(f), /one active version/);
  assert.deepEqual(f.live, before);
});

test("a new main head during uploads stops the older commit", async () => {
  const f = fixture();
  let checks = 0;
  f.checkHead = () => { if (++checks === 2) throw new Error("superseded"); };
  await assert.rejects(publish(f), /superseded/);
  assert.deepEqual(f.live, before);
});

test("an API binding to dev cannot reach production", async () => {
  const f = fixture();
  f.view = () => ({ id: next[WEB], resources: { bindings: [{ type: "service", name: "API", service: "browserwars-api-dev" }] } });
  await assert.rejects(publish(f), /production API/);
  assert.deepEqual(f.live, before);
});

test("a failed web deployment restores the API without rewriting unchanged web traffic", async () => {
  const f = fixture(), deploy = f.deploy;
  f.deploy = (name, version) => {
    if (name === WEB) throw new Error("failed");
    deploy(name, version);
  };
  await assert.rejects(publish(f), /failed/);
  assert.deepEqual(f.events.slice(2), [next[API], before[API]]);
  assert.deepEqual(f.live, before);
});

test("a timeout after activation is reconciled without resubmitting the new version", async () => {
  const f = fixture(), deploy = f.deploy;
  f.deploy = (name, version) => {
    deploy(name, version);
    if (version === next[WEB]) throw new Error("timeout");
  };
  await assert.rejects(publish(f), /timeout/);
  assert.deepEqual(f.events.slice(2), [next[API], next[WEB], before[WEB], before[API]]);
  assert.deepEqual(f.live, before);
});

test("a failed route update or a failed www check restores the web first and then the API", async () => {
  for (const step of ["routes", "probe"]) {
    const f = fixture();
    f[step] = target => { if (target !== "browserwars.ai") throw new Error("not live"); };
    await assert.rejects(publish(f), /not live/);
    assert.deepEqual(f.events.slice(-2), [before[WEB], before[API]]);
    assert.deepEqual(f.live, before);
  }
});

test("recovery refuses to overwrite a different operator's deployment", async () => {
  const f = fixture();
  f.probe = () => { f.live[WEB] = id(5); throw new Error("changed"); };
  await assert.rejects(publish(f), /externally/);
  assert.equal(f.live[WEB], id(5));
});

function delayedWeb() {
  const f = fixture(), deploy = f.deploy;
  f.deploy = (worker, version) => {
    if (version === next[WEB]) throw Object.assign(new Error("timeout"), { uncertain: true });
    deploy(worker, version);
  };
  return f;
}

test("a web write landing after the first status read is restored before the API", async () => {
  const f = delayedWeb();
  f.wait = () => { f.live[WEB] = next[WEB]; };
  await assert.rejects(publish(f), /timeout/);
  assert.deepEqual(f.events.slice(-2), [before[WEB], before[API]]);
  assert.deepEqual(f.live, before);
});

test("an unresolved web write leaves its API available and requires operator review", async () => {
  const f = delayedWeb();
  await assert.rejects(publish(f), /Unconfirmed/);
  assert.equal(f.live[API], next[API]);
});

test("a failed post-deploy read followed by a stale read cannot strand the new web version", async () => {
  const f = fixture(), status = f.status;
  let reads = 0;
  f.status = worker => {
    if (worker === WEB && f.live[WEB] === next[WEB]) {
      if (++reads === 1) throw new Error("status timeout");
      if (reads === 2) return { versions: [{ version_id: before[WEB], percentage: 100 }] };
    }
    return status(worker);
  };
  await assert.rejects(publish(f), /status timeout/);
  assert.deepEqual(f.events.slice(-2), [before[WEB], before[API]]);
  assert.deepEqual(f.live, before);
});

test("passing HTTP probes cannot hide an external API deployment", async () => {
  const f = fixture();
  f.probe = () => { f.live[API] = id(5); };
  await assert.rejects(publish(f), /externally/);
  assert.deepEqual(f.live, { [API]: id(5), [WEB]: next[WEB] });
});

test("one stale web status after a route failure cannot skip a confirmed web rollback", async () => {
  const f = fixture(), status = f.status;
  let stale = false;
  f.routes = () => { stale = true; throw new Error("route failure"); };
  f.status = worker => {
    if (worker !== WEB || !stale) return status(worker);
    stale = false;
    return { versions: [{ version_id: before[WEB], percentage: 100 }] };
  };
  await assert.rejects(publish(f), /route failure/);
  assert.deepEqual(f.events.slice(-2), [before[WEB], before[API]]);
  assert.deepEqual(f.live, before);
});
