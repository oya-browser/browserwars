// Every number the page shows comes from the copied evidence, in a default order that is not a ranking.
import { describe, expect, test } from "bun:test";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import native from "./native.json";
import oyaRerun from "./oya-rerun.json";
import oyaScript from "./script-oya-rerun.json";
import anchor from "./anchor-native.json";
import script from "./script.json";
import earlier from "./script-earlier.json";
import interrupted from "./script-interrupted.json";
import { catalogue, completeScript, RUNS, TASKS, alphabetical, nextSort, ranked, sortHosts, studies } from "./index";
import { UNMEASURED, count, millis, misses, seconds, tokens, usd } from "./format";

const [nativeStudy, scriptStudy] = studies();
const cell = (study, slug, key) => study.hosts.find((h) => h.slug === slug).cells[key];

describe("format", () => {
  test("a value the run did not record is Unmeasured, never 0", () => {
    for (const f of [seconds, millis, count, usd]) expect(f(null)).toBe(UNMEASURED);
    expect(tokens(900, null)).toBe(UNMEASURED);
    expect(count(0)).toBe("0");
  });

  test("units are printed the way the benchmark's CLI prints them", () => {
    expect(seconds(120020)).toBe("120.0 s");
    expect(millis(3351)).toBe("3,351 ms");
    expect(tokens(140499, 559)).toBe("140,499 + 559");
    expect(usd(0.001, true)).toBe("$0.001000 partial");
  });

  test("misses are listed most common first, with nothing-to-replay last and unknown reasons as recorded", () => {
    expect(misses({ fail: 1, timeout: 7 })).toBe("7 timed out, 1 wrong answer");
    expect(misses({ no_artifact: 9, cache_miss: 1, fail: 5 })).toBe("5 wrong answers, 1 cache miss, 9 with no saved workflow");
    expect(misses({ hosted_site_error: 1 })).toBe("1 test site error");
    expect(misses({ bridge_output: 1 })).toBe("1 unreadable runner response");
    expect(misses({ hosted_site_error: 2, bridge_output: 3 })).toBe("3 unreadable runner responses, 2 test site errors");
    expect(misses({ extraction_failed: 2 })).toBe("2 extraction failures");
    expect(misses({})).toBe("None");
  });
});

describe("studies", () => {
  test("hosts default to alphabetical order of their names, covering the evidence plus any missing host", () => {
    for (const [study, hosts] of [[nativeStudy, { ...native.native, anchor }], [scriptStudy, script.providers]]) {
      const names = study.hosts.map((h) => h.name);
      expect(names).toEqual([...names].sort((a, b) => (a < b ? -1 : 1)));
      expect(study.hosts.filter((h) => h.status !== "Not measured").map((h) => h.slug).sort()).toEqual(Object.keys(hosts).sort());
      expect(names.every(Boolean)).toBe(true);
    }
    expect(alphabetical(["browserbase", "browser-use"])).toEqual(["browser-use", "browserbase"]);
  });

  test("Anchor keeps its 20 first runs without borrowing an unrelated replay or scoring skipped sessions", () => {
    expect(anchor.reference).toBe(native.runs[0]);
    expect(anchor.tasks).toEqual(native.tasks);
    expect(anchor.rounds).toBe(native.rounds);
    expect(anchor.timeout_s).toBe(native.timeout_s);
    const host = nativeStudy.hosts.find((h) => h.slug === "anchor");
    expect(host.status).toBeUndefined();
    expect(host.cells.firstPassed).toEqual({ value: anchor.first.passed, text: `${anchor.first.passed}/${TASKS}` });
    expect(anchor.sources.flatMap((s) => s.tasks)).toEqual(native.tasks);
    expect(anchor.sources.map((s) => s.tasks.length)).toEqual([16, 0, 4]);
    expect(host.cells.firstMisses.text).toBe(misses(anchor.first.misses));
    expect(host.cells.firstTime.text).toContain(seconds(anchor.first.completion_ms));
    expect(anchor.replay).toBeNull();
    const skipped = { saves: "No workflow saved", replayPassed: "No paired replays for 9 passes",
      replayTime: "No paired replays", replayCalls: "No paired replays", replayMisses: "No paired replays" };
    for (const [key, text] of Object.entries(skipped)) {
      expect(host.cells[key]).toEqual({ value: null, text });
    }
  });

  test("each native value is the evidence's own", () => {
    for (const slug of ["browser-use", "browserbase", "oya"]) {
      const { first, replay } = (slug === "oya" ? oyaRerun : native).native[slug];
      expect(cell(nativeStudy, slug, "firstPassed")).toEqual({ value: first.passed, text: `${first.passed}/${TASKS}` });
      expect(cell(nativeStudy, slug, "replayPassed").value).toBe(replay.passed / first.passed * 100);
      expect(cell(nativeStudy, slug, "replayMisses").text).toBe(String(first.passed - replay.passed));
      expect(cell(nativeStudy, slug, "firstMisses").text).toBe(misses(first.misses));
      expect(cell(nativeStudy, slug, "firstTime").text).toBe(`${seconds(first.completion_ms)} (${first.passed} runs)`);
      expect(cell(nativeStudy, slug, "firstTokens").text).toBe(`${tokens(first.input, first.output)} (${first.passed} runs)`);
    }
    const { replay } = oyaRerun.native.oya;
    expect(cell(nativeStudy, "oya", "replayTime").text).toBe(`${seconds(replay.completion_ms)} (${replay.passed} runs)`);
    expect(cell(nativeStudy, "oya", "replayCalls").text).toBe(`0 in ${replay.passed} runs`);
  });

  test("one successful replay has a singular sample size in both columns", () => {
    expect(cell(nativeStudy, "browserbase", "replayTime").text).toBe("13.4 s (1 run)");
    expect(cell(nativeStudy, "browserbase", "replayCalls").text).toBe("0 in 1 run");
  });

  test("the archived denominator includes placeholders for failed first runs", () => {
    for (const slug of ["browser-use", "browserbase", "oya"]) {
      for (const arm of ["first", "replay"]) {
        const { passed, misses: missed } = native.native[slug][arm];
        expect(passed + Object.values(missed).reduce((a, b) => a + b, 0)).toBe(TASKS);
      }
    }
  });

  test("a measured zero keeps its number; a median with no passed run has words and no number", () => {
    expect(cell(nativeStudy, "browser-use", "replayPassed")).toEqual({ value: 0, text: "0/11 (0%)" });
    expect(cell(nativeStudy, "browser-use", "replayTime")).toEqual({ value: null, text: "No replay passed" });
    expect(cell(nativeStudy, "browser-use", "replayCalls")).toEqual({ value: null, text: "No replay passed" });
  });

  test("medians over different tasks are never a number to chart or sort", () => {
    for (const key of ["firstTime", "firstTokens", "replayTime", "replayCalls"]) {
      const metric = nativeStudy.metrics.find((m) => m.key === key);
      expect([metric.chart, metric.direction]).toEqual([false, "none"]);
      expect(nativeStudy.hosts.every((h) => h.cells[key].value === null)).toBe(true);
    }
  });

  test("the current run never inherits a previous interruption", () => {
    expect(nativeStudy.runs).toEqual([...native.runs, ...RUNS.rerun]);
    expect(nativeStudy.caveat.includes("Task 183 was rerun")).toBe(native.discarded.length > 0);
    expect(native.tasks.length).toBe(20);
    expect(new Set(native.tasks).size).toBe(20);
  });

  test("a host without the feature has its reason and no numbers", () => {
    for (const slug of ["kernel", "steel"]) {
      const host = nativeStudy.hosts.find((h) => h.slug === slug);
      expect(host.note.length).toBeGreaterThan(0);
      expect(Object.values(host.cells).every((c) => c.value === null && c.text === "Not offered")).toBe(true);
    }
  });

  test("each script value is the evidence's own, and a partial cost says so", () => {
    for (const host of scriptStudy.hosts) {
      if (host.status === "Not measured") continue;
      const p = (host.slug === "oya" ? oyaScript : script).providers[host.slug];
      const c = host.cells;
      expect([c.passed.text, c.handover.value, c.firstPage.value, c.script.value, c.roundTrip.value, c.cost.value, c.billed.value])
        .toEqual([`${p.passed}/${p.attempts}`, p.handover_ms, p.ready_ms, p.script_ms, p.roundtrip_ms, p.usd, p.bill_ms]);
      expect(c.cost.text).toBe(usd(p.usd, p.partial));
      expect(Boolean(c.cost.partial)).toBe(Boolean(p.partial));
    }
  });

  test("every metric has a definition, and every charted one a unit", () => {
    for (const m of [...nativeStudy.metrics, ...scriptStudy.metrics]) {
      expect(m.define.length).toBeGreaterThan(0);
      if (m.chart) expect(m.unit.length).toBeGreaterThan(0);
    }
  });
});

describe("sort", () => {
  test("no sort keeps A–Z", () => {
    expect(sortHosts(nativeStudy.hosts, null)).toBe(nativeStudy.hosts);
  });

  test("hosts with nothing to compare stay last, A–Z, in both directions", () => {
    for (const dir of ["asc", "desc"]) {
      const order = sortHosts(nativeStudy.hosts, { key: "replayPassed", dir }).map((h) => h.slug);
      expect(order.slice(3)).toEqual(["anchor", "kernel", "steel"]);
    }
  });

  test("a ranking is best first for the metric's direction, ties share a rank, and no number means no rank", () => {
    const host = (slug, value) => ({ slug, name: slug, cells: { m: { value, text: "" } } });
    const hosts = [host("a", 5), host("b", null), host("c", 9), host("d", 5)];
    const places = (direction) => ranked("m", direction, hosts).map((p) => [p.host.slug, p.rank]);
    expect(places("higher")).toEqual([["c", 1], ["a", 2], ["d", 2], ["b", null]]);
    expect(places("lower")).toEqual([["a", 1], ["d", 1], ["c", 3], ["b", null]]);
    expect(places("none")).toEqual([["a", null], ["b", null], ["c", null], ["d", null]]);
  });

  test("lowest first, then highest first", () => {
    const asc = sortHosts(scriptStudy.hosts, { key: "handover", dir: "asc" }).map((h) => h.cells.handover.value).filter((v) => v !== null);
    expect(asc).toEqual([...asc].sort((a, b) => a - b));
    const desc = sortHosts(scriptStudy.hosts, { key: "handover", dir: "desc" }).map((h) => h.cells.handover.value).filter((v) => v !== null);
    expect(desc).toEqual([...asc].reverse());
  });

  test("clicking a column sorts lowest first, again flips it, another column starts lowest first", () => {
    expect(nextSort(null, "script")).toEqual({ key: "script", dir: "asc" });
    expect(nextSort({ key: "script", dir: "asc" }, "script")).toEqual({ key: "script", dir: "desc" });
    expect(nextSort({ key: "script", dir: "desc" }, "cost")).toEqual({ key: "cost", dir: "asc" });
  });
});

describe("evidence copies", () => {
  const source = (name) => join(import.meta.dir, "../../../bench/hosts/runs", RUNS[name].join("+"),
    ["native", "rerun"].includes(name) && RUNS[name].length === 1 ? "aggregate.json" : "summary.json");
  // runs/ is not in git, so this only checks a machine that holds the evidence.
  for (const [name, copy] of [["native", native], ["rerun", oyaRerun], ["scriptRerun", oyaScript], ["script", script], ["interrupted", interrupted]]) {
    test.skipIf(!existsSync(source(name)))(`the ${name} copy is unchanged from its evidence`, () => {
      expect(copy).toEqual(JSON.parse(readFileSync(source(name), "utf8")));
    });
  }
});

test("only complete schedules with common passes can supply the ranked script charts", () => {
  expect(completeScript(script)).toBe(true);
  for (const report of [earlier, interrupted, { ...script, shared_rounds: 0 }]) {
    expect(completeScript(report)).toBe(false);
  }
  expect(scriptStudy.interrupted.map((r) => [r.attempts, r.scheduled, r.shared])).toEqual([[30, 36, 4], [24, 36, 4]]);
  expect(scriptStudy.intro).toContain(`${script.shared_rounds} rounds every host passed`);
});

test("the first interruption contains only four rounds per provider and stays separate", () => {
  const first = scriptStudy.interrupted.find((r) => r.source === RUNS.earlier[0]);
  for (const host of first.hosts) {
    expect(host.cells.passed.text).toBe("4/4");
    expect(host.cells.handover.value).toBe(earlier.providers[host.slug].handover_ms);
  }
});

test("all 48 published study and host combinations are accounted for, with three native exceptions", () => {
  const entries = catalogue();
  expect(entries).toHaveLength(8);
  const hosts = entries.flatMap((study) => {
    expect(study.status).toBe("Measured");
    expect(study.hosts.map((h) => h.slug)).toEqual(["anchor", "browser-use", "browserbase", "kernel", "oya", "steel"]);
    return study.hosts.filter((host) => host.status).map((host) => [study.id, host.slug, host.status]);
  });
  expect(hosts).toEqual([
    ["native", "kernel", "Not offered"], ["native", "steel", "Not offered"],
  ]);
});
