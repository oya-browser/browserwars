// Complete, public evidence only. Unavailable measurements and failed checks stay distinguishable.
import { expect, test } from "bun:test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { catalogue, ranked } from "./index";
import { measured } from "./infrastructure";
import { plans } from "./plans";
import { infraRerun, oyaInfra } from "./rerun";
import { snapshots } from "./snapshots";

const [id, original] = snapshots.compatibility;
const compatibility = plans.find((p) => p.id === "compatibility");

for (const [study, [run, evidence]] of Object.entries(snapshots)) {
  const path = join(import.meta.dir, "../../../bench/hosts/runs", run, "summary.json");
  test.skipIf(!existsSync(path))(`${study} matches the completed evidence file`, () => {
    expect(evidence).toEqual(JSON.parse(readFileSync(path, "utf8")));
  });
  test(`${study} retains one row per host and reports its source`, () => {
    const report = catalogue().find((s) => s.id === study);
    expect(report.status).toBe("Measured");
    expect(report.runs).toEqual([run, infraRerun(study)[0]]);
    expect(report.intro).toContain("Oya was run again by itself on December 20, 2026 on v1.0.398.");
    expect(report.hosts.map((h) => h.slug)).toEqual(["anchor", "browser-use", "browserbase", "kernel", "oya", "steel"]);
    expect(report.hosts.every((h) => report.metrics.every((m) => h.cells[m.key]))).toBe(true);
  });
}

for (const [run, evidence] of Object.entries(oyaInfra)) {
  const path = join(import.meta.dir, "../../../bench/hosts/runs", run, "summary.json");
  test.skipIf(!existsSync(path))(`Oya's ${evidence.plan.study} rerun matches the completed evidence file`, () => {
    expect(evidence).toEqual(JSON.parse(readFileSync(path, "utf8")));
  });
  test(`Oya's ${evidence.plan.study} rerun supplies only Oya's row`, () => {
    const report = catalogue().find((s) => s.id === evidence.plan.study);
    expect(evidence.plan.providers).toEqual(["oya"]);
    expect(report.runs).toContain(run);
    expect(report.caveat).toContain("The other hosts’ results are from December 16, 2026.");
  });
}

test("partial, duplicate, wrong-protocol or uncertain evidence produces no ranks", () => {
  for (const invalidate of [
    (r) => r.complete = false, (r) => r.attempts.pop(), (r) => r.attempts[0] = r.attempts[1],
    (r) => r.attempts[1].cleanup_failed = true, (r) => r.plan.protocol = "other",
    (r) => delete r.attempts[0].cleanup_failed, (r) => r.attempts[1].outcome = "pending",
    (r) => r.plan.settings.checks.pop(), (r) => r.plan.providers.pop(),
  ]) {
    const evidence = structuredClone(original);
    invalidate(evidence);
    const entry = measured(compatibility, id, evidence);
    expect(entry.status).toBe("Interrupted");
    expect(entry.hosts).toBeUndefined();
  }
});

test("zero checks passed, incomplete checks and unavailable sessions remain distinct", () => {
  const evidence = structuredClone(original);
  const [oya, use, base, steel] = evidence.attempts;
  oya.metrics = { form: false, frame: false, shadow: false };
  use.metrics.frame = null;
  base.outcome = "timeout";
  steel.outcome = "unavailable";
  const report = measured(compatibility, id, evidence);
  const metric = report.metrics.find((m) => m.key === "passed");
  const places = ranked(metric.key, metric.direction, report.hosts);
  expect(places.map((p) => [p.host.slug, p.rank])).toEqual([
    ["anchor", 1], ["kernel", 1], ["oya", 3], ["browser-use", null], ["browserbase", null], ["steel", null],
  ]);
  const cells = (slug) => report.hosts.find((h) => h.slug === slug).cells;
  expect(cells("oya").passed).toEqual({ text: "0/3", value: 0 });
  expect(cells("browser-use").passed.text).toBe("Incomplete");
  expect(cells("browserbase").passed.text).toBe("Timed out");
  expect(cells("steel").passed.text).toBe("Unavailable");
  expect(cells("anchor").passed.text).toBe("3/3");
});

test("failed transfers never win timing ranks even with an apparent zero duration", () => {
  const evidence = structuredClone(original);
  evidence.plan.study = "transfer";
  evidence.plan.settings = {bytes: 65536};
  evidence.attempts[0].metrics = {upload_intact: false, upload_ms: 0};
  evidence.attempts[1].metrics = {upload_intact: true, upload_ms: 0};
  const report = measured(plans.find((p) => p.id === "transfer"), id, evidence);
  const ranks = ranked("upload_ms", "lower", report.hosts);
  expect(ranks[0].host.slug).toBe("browser-use");
  expect(ranks.find((r) => r.host.slug === "oya").rank).toBeNull();
});
