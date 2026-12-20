// Check every public text entry point against the formatted catalogue, never private run files.
import { expect, test } from "bun:test";
import { GET as summary } from "../llms.txt/route";
import { GET as wellKnown } from "../.well-known/llms.txt/route";
import { GET as docs } from "../docs.txt/route";
import { GET as singular } from "../llm.txt/route";
import { GET as full } from "../llms-full.txt/route";
import { anchorEvidence, catalogue } from "../results";

const HOME = "https://browserwars.ai/";
const index = await summary().text();
const report = await full().text();

test("every index alias returns identical public UTF-8 Markdown and links to the full report", async () => {
  for (const get of [summary, wellKnown, docs, singular, full]) {
    const response = get();
    expect(response.status).toBe(200);
    expect(response.headers.get("content-type")).toBe("text/plain; charset=utf-8");
    expect(response.headers.get("cache-control")).toContain("public");
    expect(response.headers.get("link")).toBe(`<${HOME}>; rel="canonical"`);
    if (get !== full) expect(await response.text()).toBe(index);
  }
  expect(index).toContain(HOME + "llms-full.txt");
  expect(index).not.toBe(report);
});

test("both text representations disclose the publisher, evidence coverage and working study anchors", () => {
  for (const text of [index, report]) {
    expect(text.startsWith("# BrowserWars\n\n> ")).toBe(true);
    expect(text).toContain("Oya Browser publishes this report and is one of the hosts tested");
    expect(text).toContain(HOME + "#method");
    expect(text).not.toMatch(/undefined|NaN|session_id|api_key|[\\/]Users[\\/]|[\u2013\u2014]/i);
    for (const study of catalogue()) {
      expect(text).toContain(`[${study.title}](${HOME}#${study.id})`);
      expect(text).toContain(study.intro);
    }
  }
});

test("every full section preserves the visible cells, units, caveats and run provenance", () => {
  for (const study of catalogue().filter(entry => entry.status === "Measured")) {
    const section = report.split(`## [${study.title}]`)[1].split("\n## [")[0];
    for (const value of [study.day, study.caveat, ...study.runs, ...(study.checks ?? [])]) expect(section).toContain(value);
    for (const metric of study.metrics) expect(section).toContain(metric.define);
    for (const host of study.hosts) {
      const row = section.split("\n").find(line => line.startsWith(`| ${host.name} |`));
      if (host.status) expect(row).toContain(host.note);
      else for (const metric of study.metrics) expect(row).toContain(host.cells[metric.key].text);
    }
  }
});

test("only the confirmed billing rejection is attributed to billing", () => {
  expect(report).toContain("Billing blocked startup for task 291.");
  expect(report).toContain("Startup failed for task 288.");
  expect(report).not.toContain("Billing blocked startup for task 288");
});

test("paired zeroes, unpaired trials and interrupted schedules stay distinct", () => {
  expect(report).toContain("0/11 (0%)");
  expect(report).toContain("No paired replays for 9 passes");
  expect(report).toContain("Gemini reads the final answer afterward");
  expect(report).toContain("excluded from N+1");
  expect(report).toContain("Navigation model calls Not reported");
  for (const { run } of anchorEvidence.sources) expect(report).toContain(run);
  for (const study of catalogue()) {
    for (const trial of study.automation?.trials ?? []) expect(report).toContain(trial.source);
    for (const history of study.interrupted ?? []) {
      expect(report).toContain(`Interrupted on ${history.day} (excluded from rankings)`);
      expect(report).toContain(history.reason);
    }
  }
});
