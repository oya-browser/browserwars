// Concurrency runs are per account. Only compatible, complete sets can be displayed together.
import { expect, test } from "bun:test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import data from "./concurrency.json";
import { concurrency } from "./concurrency";
import { plans } from "./plans";
import { ranked } from "./index";

const plan = plans.find((p) => p.id === "concurrency");
for (const [run, evidence] of Object.entries(data)) {
  const path = join(import.meta.dir, "../../../bench/hosts/runs", run, "summary.json");
  test.skipIf(!existsSync(path))(`${run} matches the independent account run`, () => {
    expect(evidence).toEqual(JSON.parse(readFileSync(path, "utf8")));
  });
}

test("only ready counts have ranks across separate account runs", () => {
  const report = concurrency(plan, data);
  expect(report.runs).toEqual(Object.keys(data));
  expect(report.metrics.filter((m) => m.direction !== "none").map((m) => m.key)).toEqual(["ready"]);
  expect(report.caveat).toContain("Account tiers are undisclosed.");
  expect(report.hosts.map((h) => h.slug)).toEqual(["anchor", "browser-use", "browserbase", "kernel", "oya", "steel"]);
  for (const { cells } of report.hosts) {
    expect(cells.plan.text).toBe("Undisclosed");
    expect(cells.ready.text).toBe("2/2");
  }
});

test("mismatches, duplicate accounts, partial data and unconfirmed cleanup cannot enter a comparison", () => {
  for (const invalidate of [
    (r) => r.complete = false, (r) => r.plan.settings.sessions++, (r) => r.plan.protocol = "unknown",
    (r) => r.plan.providers.push("kernel"), (r) => r.attempts[0].provider = "kernel",
    (r) => r.attempts[0].cleanup_failed = true, (r) => r.attempts[0].metrics.ready++,
    (r) => r.attempts[0].metrics.requested++, (r) => r.attempts.push(r.attempts[0]),
    (r, other) => Object.assign(r, other),
  ]) {
    const sources = structuredClone(data);
    invalidate(...Object.values(sources));
    expect(concurrency(plan, sources).status).toBe("Interrupted");
  }
});

test("zero and one ready hide any duration while two ready allow a real zero", () => {
  const sources = structuredClone(data);
  const attempts = Object.values(sources).map((r) => r.attempts[0]);
  attempts[0].metrics.ready = 0;
  attempts[1].metrics.ready = 1;
  attempts[2].metrics.all_ready_ms = 0;
  attempts[3].outcome = "timeout";
  attempts[4].outcome = "unavailable";
  delete attempts[5].metrics.all_ready_ms;
  const { hosts, metrics } = concurrency(plan, sources);
  const ready = metrics.find((m) => m.key === "ready");
  const ranks = ranked(ready.key, ready.direction, hosts);
  expect(ranks.map((r) => r.rank)).toEqual([1, 1, 3, 4, null, null]);
  expect(ranks[0].host.cells.ready.text).toBe("2/2");
  const cells = (idx) => hosts.find((h) => h.slug === attempts[idx].provider).cells;
  expect(cells(0).ready).toEqual({ value: 0, text: "0/2" });
  expect(cells(0).time.text).toBe("Unmeasured");
  expect(cells(1).time.text).toBe("Unmeasured");
  expect(cells(2).time.text).toBe("0 ms");
  expect(cells(3).ready.text).toBe("Timed out");
  expect(cells(4).ready.text).toBe("Unavailable");
  expect(cells(5).time.text).toBe("Unmeasured");
});
