// Evidence dates, placement attestations and shared medians must belong to the same source.
import { expect, test } from "bun:test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { catalogue, RUNS } from "./index";
import { completeAnchor, completeScript, evidenceDay, placementNote, verifiedAgentModel } from "./evidence";
import script from "./script.json";
import placements from "./placements.json";

test("an Anchor supplement must account for every first run with the same tasks, model and budget", () => {
  const primary = { runs: RUNS.native, tasks: [0, 5], rounds: 1, timeout_s: 120 };
  const model = verifiedAgentModel(RUNS);
  const source = { run: "20261218T000000000001Z", day: "2026-12-18", tasks: primary.tasks, interruption: null };
  const sample = { ...primary, reference: primary.runs[0], sources: [source],
    requested: model.requested, agent_models: { [model.requested]: 1 }, extraction_model: model.reported,
    first: { passed: 1, misses: { timeout: 1 } }, replay: null };
  expect(completeAnchor(sample, primary, model)).toEqual({ attempts: 2, complete: true });
  expect(completeAnchor(sample, primary, null)).toBeNull();
  const split = [{ ...source, tasks: [0] }, { ...source, tasks: [5], run: "20261218T000000000002Z" }];
  expect(completeAnchor({ ...sample, sources: split }, primary, model)).toEqual({ attempts: 2, complete: true });
  expect(completeAnchor({ ...sample, sources: [split[0]], first: { passed: 1, misses: {} } }, primary, model))
    .toEqual({ attempts: 1, complete: false });
  for (const change of [{ reference: "different" }, { tasks: [5, 5] }, { rounds: 2 }, { timeout_s: 90 },
    { agent_models: {} }, { agent_models: { unknown: 1 } }, { requested: "other" }, { extraction_model: "other" },
    { first: { passed: 1, misses: {} } }, { first: { passed: -1, misses: { timeout: 3 } } },
    { replay: { passed: 0 } }, { sources: [{ ...source, day: "2026-12-16" }] }, { sources: [source, source] },
    { sources: [split[0]] }, { sources: [split[0], { ...split[1], tasks: [0] }] }]) {
    expect(completeAnchor({ ...sample, ...change }, primary, model)).toBeNull();
  }
});

test("model attribution expires when either verified run changes or a new run joins the study", () => {
  expect(verifiedAgentModel(RUNS)).toEqual({ requested: "gemini-3.5-flash", reported: "gemini-3.6-flash" });
  for (const name of ["native", "baseline", "rerun"]) {
    for (const sources of [[], ["different"], [...RUNS[name], "additional"]]) {
      expect(verifiedAgentModel({ ...RUNS, [name]: sources })).toBeNull();
    }
  }
});

test("each panel and interruption keeps its own UTC date", () => {
  for (const study of catalogue()) {
    // Oya's later rerun is dated in the study's own words and in each of its dataset rows.
    for (const run of study.runs.filter((id) => !RUNS.reruns.includes(id))) expect(study.day.replaceAll("-", "")).toBe(run.slice(0, 8));
    for (const report of study.interrupted ?? []) expect(report.day.replaceAll("-", "")).toBe(report.source.slice(0, 8));
  }
  expect(evidenceDay("20270101T000000000001Z-infra")).toBe("2027-01-01");
  expect(() => evidenceDay("20260230T000000000001Z")).toThrow();
  expect(() => evidenceDay("no-date")).toThrow();
});

test("unrelated, negative or incomplete worker counts cannot label a new run", () => {
  const record = { warm: 6, daytona: 0, unverified: 0, release: "v1.0.385" };
  expect(placementNote("fresh", 6, { old: record })).toBe("");
  expect(placementNote("fresh", 5, { fresh: record })).toBe("");
  expect(placementNote("fresh", 6, { fresh: { ...record, warm: 7, daytona: -1 } })).toBe("");
  expect(placementNote("fresh", 6, { fresh: record })).toContain("Oya v1.0.385 starts · 6 warm");
});

test("a mixed placement does not imply the warm worker release ran everywhere", () => {
  const mixed = { warm: 4, daytona: 1, unverified: 1, release: "v1.0.385" };
  expect(placementNote("run", 6, { run: mixed })).toBe(" Oya starts · 4 warm · 1 Daytona · 1 unverified.");
});

test("failed attempts in the same round count once against the shared denominator", () => {
  const report = structuredClone(script);
  report.shared_rounds = 5;
  for (const provider of Object.values(report.providers)) provider.passed = 6;
  report.errors = ["oya", "steel"].map((provider) => {
    report.providers[provider].passed--;
    return { provider, task: 344, round: 2, outcome: "fail", cleanup_failed: false };
  });
  expect(completeScript(report)).toBe(true);
  expect(completeScript({ ...report, shared_rounds: 4 })).toBe(false);
  for (const patch of [{ round: 7 }, { provider: "steel" }, { task: 41 }, { cleanup_failed: true }]) {
    expect(completeScript({ ...report, errors: [{ ...report.errors[0], ...patch }, report.errors[1]] })).toBe(false);
  }
  report.providers.oya.passed++;
  expect(completeScript(report)).toBe(false);
});

for (const [run, placement] of Object.entries(placements)) {
  test(`worker totals for ${run} appear only when its study is published`, () => {
    const owners = catalogue().filter((s) => s.runs.includes(run));
    const starts = placement.warm + placement.daytona + placement.unverified;
    expect(placementNote(run, starts)).not.toBe("");
    if (RUNS.reuse.includes(run)) {
      expect(owners).toHaveLength(0);
      return;
    }
    expect(owners).toHaveLength(1);
    expect(owners[0].caveat).toContain(placementNote(run, starts));
  });
  const file = join(import.meta.dir, "../../../bench/hosts/runs", run, "placement.json");
  test.skipIf(!existsSync(file))(`${run} matches the private worker observations`, () => {
    const observation = JSON.parse(readFileSync(file, "utf8"));
    expect(observation.source).toBe(run);
    expect(observation.stillActive).toBe(0);
    if (placement.release) expect(observation.release).toBe(placement.release);
    for (const kind of ["warm", "daytona", "unverified"]) {
      expect(placement[kind]).toBe(observation.assignments.filter((value) => value === kind).length);
    }
  });
}
