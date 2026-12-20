// Check public artifacts through the same exporter and ranking logic used by readers.
import { expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { catalogue } from "../app/results";
import { csvField, measurements, publicFiles } from "./dataset";

const root = new URL("../../", import.meta.url);
const read = name => readFileSync(new URL(name, root), "utf8");
const studies = catalogue().filter(study => study.status === "Measured");
const rows = measurements(studies);
const row = (study, metric, host) => rows.find(r => r.study === study && r.metric === metric && r.host === host);
const files = publicFiles();

test("the checked-in CSV and JSON are byte-for-byte reproducible", () => {
  for (const [file, text] of Object.entries(files)) expect(read(`data/${file}`)).toBe(text);
});

test("each of the eight studies links a technical article and covers all host and metric pairs", () => {
  const guide = read("README.md");
  expect(studies).toHaveLength(8);
  expect(rows).toHaveLength(222);
  for (const study of studies) {
    const path = `docs/studies/${study.id}.md`;
    const article = read(path);
    expect(guide).toContain(`](${path})`);
    expect(article).toContain(`https://browserwars.ai/#${study.id}`);
    expect(article).toContain(`make bench ARGS="--study ${study.id}`);
    expect(article).not.toContain("--run");
    expect(article).toContain("../../data/measurements.csv");
    expect(study.hosts).toHaveLength(6);
    for (const metric of study.metrics) {
      const matches = rows.filter(r => r.study === study.id && r.metric === metric.key);
      expect(matches.map(r => r.host).sort()).toEqual(study.hosts.map(h => h.name).sort());
    }
  }
});

test("missing replays are distinct from measured zero and ties share a rank", () => {
  expect(row("native", "replayPassed", "Browser Use")).toMatchObject({
    value: 0, numerator: "0", denominator: "9", rank: 3,
  });
  expect(row("native", "replayPassed", "Anchor Browser")).toMatchObject({
    rank: null, value: null, observed_from: "2026-12-20", note: "No paired replays for 9 passes",
  });
  expect(row("native", "firstPassed", "Oya")).toMatchObject({ rank: 1, observed_from: "2026-12-20", observed_to: "2026-12-20" });
  for (const host of ["Anchor Browser", "Browser Use", "Browserbase"]) expect(row("native", "firstPassed", host).rank).toBe(2);
  expect(row("concurrency", "time", "Oya").rank).toBeNull();
});

test("answer timings stop before the grader runs", () => {
  const { studies } = JSON.parse(files["studies.json"]);
  for (const key of ["firstTime", "completion"]) {
    const metric = studies.flatMap(study => study.metrics).find(metric => metric.key === key);
    expect(metric.define).toMatch(/excludes grading/i);
  }
});

test("duration units and incomplete prices match the report", () => {
  expect(row("script", "billed", "Oya")).toMatchObject({ unit: "seconds", value: 11.324, observed_from: "2026-12-20" });
  expect(row("script", "firstPage", "Oya")).toMatchObject({ unit: "ms", value: 6022.5 });
  expect(row("script", "firstPage", "Browserbase").observed_from).toBe("2026-12-20");
  expect(row("script", "cost", "Anchor Browser")).toMatchObject({ unit: "USD", partial: true });
});

test("unranked trials and earlier interruptions never supply a main observation", () => {
  const summary = JSON.parse(files["studies.json"]);
  const extra = JSON.parse(files["supplements.json"]);
  expect(summary.publisher).toContain("Oya Browser");
  expect(extra.excludedFromRankings).toBe(true);
  expect(extra.anchorAutomation).toHaveLength(2);
  expect(extra.interrupted).toHaveLength(2);
  const mainRuns = summary.studies.flatMap(study => study.runs);
  for (const trial of [...extra.interrupted, ...extra.anchorAutomation]) {
    expect(mainRuns).not.toContain(trial.source);
    expect(files["measurements.csv"]).not.toContain(trial.source);
  }
});

test("CSV escapes punctuation, separates blanks and refuses formulas", () => {
  expect(csvField('a,b"c\n')).toBe('"a,b""c\n"');
  expect(csvField(null)).toBe("");
  expect(csvField(0)).toBe("0");
  for (const text of ["=1", " +1", "\t-1", "@formula"]) expect(() => csvField(text)).toThrow("Unsafe");
});
