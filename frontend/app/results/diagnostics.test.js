// Only public summary fields belong in the site. Never import run logs or attempt records.
import { expect, test } from "bun:test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { RUNS, ranked } from "./index";
import { diagnostics, pairDetails } from "./diagnostics";
import baseline from "./baseline.json";
import reuse from "./reuse.json";

for (const [id, report] of Object.entries({baseline, reuse})) {
  const path = join(import.meta.dir, "../../../bench/hosts/runs", RUNS[id][0], "summary.json");
  test.skipIf(!existsSync(path))(`${id} includes just the original exclusions and aggregates`, () => {
    const { providers, exclusions } = JSON.parse(readFileSync(path, "utf8"));
    expect(report).toEqual({ providers, exclusions });
  });

  test(`${id} keeps every host and denominator and only ranks the charted observations`, () => {
    const study = diagnostics().find((s) => s.id === id);
    expect(study.hosts).toHaveLength(6);
    const direction = id === "baseline" ? "lower" : "higher";
    for (const m of study.metrics) expect(m.direction).toBe(m.chart ? direction : "none");
    for (const host of study.hosts) {
      if (!report.providers[host.slug]) {
        expect(host.status).toBe("Not measured");
        expect(Object.values(host.cells).every((cell) => cell.value === null)).toBe(true);
        continue;
      }
      const row = report.providers[host.slug];
      expect(Object.keys(host.cells).sort()).toEqual(study.metrics.map((m) => m.key).sort());
      if (id === "baseline") expect(host.cells.passed.text).toBe(`${row.passed}/${row.attempts}`);
      else {
        expect(host.cells.matched.text).toBe(`${row.matched}/${row.blocks}`);
        const started = row.blocks * 3 - row.skipped;
        expect(host.cells.passed.text).toBe(`${started - row.failures}/${started}`);
        expect(host.cells.speed.text).toBe(pairDetails(row.pairs));
      }
    }
  });
}

test("shared-agent cards need a complete common pass before comparing observations", () => {
  for (const change of [
    (run) => run.providers.oya.passed = 0,
    (run) => run.providers.kernel.matched_successes = 0,
    (run) => run.providers.steel.attempts++,
    (run) => run.exclusions.push("incomplete schedule"),
  ]) {
    const run = structuredClone(baseline);
    change(run);
    const [shared] = diagnostics(run);
    expect(shared.metrics.every((m) => m.direction === "none")).toBe(true);
  }
});

test("incomplete or unequal workflow schedules cannot rank raw counts", () => {
  for (const change of [
    (run) => run.providers.oya.blocks--,
    (run) => run.exclusions.push("incomplete schedule"),
    (run) => Object.values(run.providers).forEach((p) => p.blocks = 0),
  ]) {
    const run = structuredClone(reuse);
    change(run);
    const [, workflows] = diagnostics(baseline, run);
    expect(workflows.metrics.every((m) => m.direction === "none")).toBe(true);
  }
});

test("workflow ranks skip places after ties and count measured zeros", () => {
  const [, study] = diagnostics();
  expect(study.metrics.find((m) => m.key === "matched").max).toBe(4);
  const places = (key) => ranked(key, study.metrics.find((m) => m.key === key).direction, study.hosts).map((p) => p.rank);
  expect(places("saved")).toEqual([1, 1, 3, 3, 3, 6]);
  expect(places("matched")).toEqual([1, 2, 2, 2, 2, 2]);
  expect(places("speed")).toEqual(Array(study.hosts.length).fill(null));
});

test("every matched pair retains its own task and round", () => {
  expect(pairDetails([])).toBe("No matched pair");
  expect(pairDetails([{ task: 209, round: 1, speedup: 1.3 }, { task: 344, round: 2, speedup: 0.5 }]))
    .toBe("1.30× (task 209, round 1)\n0.50× (task 344, round 2)");
});
