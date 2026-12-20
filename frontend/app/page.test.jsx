// Verify the first response carries the results, states their limits once in the methodology, works before hydration, and ranks hosts only by a metric's own numbers.
import { expect, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";
import Home from "./page";
import { metadata } from "./layout";
import { Chart } from "./view/Chart";
import { Compare } from "./view/Compare";
import { catalogue, RUNS, studies } from "./results";
import native from "./results/native.json";
import pilots from "./results/anchor-automation.json";

const html = renderToStaticMarkup(<Home />);
const text = html.replace(/<[^>]+>/g, " ");
const [nativeStudy, scriptStudy] = studies();

test("the header and footer link to the public source before hydration", () => {
  const repository = 'href="https://github.com/oya-browser/browserwars"';
  const header = html.match(/<header\b[^>]*>.*?<\/header>/s)[0];
  const footer = html.match(/<footer\b[^>]*>.*?<\/footer>/s)[0];
  const [icon, textLink] = [header, footer].map(region => {
    const matches = region.match(/<a\b[^>]*>.*?<\/a>/gs).filter(link => link.includes(repository));
    expect(matches).toHaveLength(1);
    expect(matches[0]).not.toContain("target=");
    return matches[0];
  });
  expect(icon).toContain('aria-label="View source on GitHub"');
  expect(icon).toMatch(/<svg\b[^>]*aria-hidden="true"/);
  expect(textLink).toContain(">View source on GitHub</a>");
  expect(header).toContain('href="https://oyabrowser.com"');
  expect(footer).toContain('href="#top"');
});

// Read rendered ranks, including their accessible prefix, independently of the sorting helper.
function places(chart) {
  return [...chart.matchAll(/<li\b[^>]*>(.*?)<\/li>/gs)].map(([, row]) => [
    row.match(/class="sr">Rank <\/span>(\d+)/)?.[1] ?? "",
    row.match(/class="who">([^<]+)/)?.[1],
  ]);
}

test("the summary, both categories, the disclosure and both evidence paths are in the first response", () => {
  for (const item of ["across six hosts. Coverage varies by study.", "Own agents", "Same script",
    "Ranks describe this run. Ties share a rank.", "Built by Oya Browser, one of the hosts tested",
    ...nativeStudy.runs.map((id) => `bench/hosts/runs/${id}`),
    `bench/hosts/runs/${scriptStudy.runs[0]}`, "Methodology"]) {
    expect(text).toContain(item);
  }
  expect(text).toContain("8 studies measured");
  expect(text).not.toContain("0 not run");
  expect(text).toContain("4 hosts tested · 3 with paired replays");
  expect(text.match(/6 of 6 hosts tested/g)).toHaveLength(7);
  expect(text).not.toContain("one round, one task");
  expect(html).not.toContain("GEMINI_API_KEY");
});

// Scope repeated table headings and values to their own section.
const section = (id) => html.split(`<section id="${id}"`)[1].split("</section>")[0];

test("all studies and methodology are readable without hydration or opening a disclosure", () => {
  expect(html).not.toMatch(/<details|<summary|role="tab| hidden=/);
  for (const study of catalogue()) {
    const report = section(study.id);
    expect(report).toContain(`<h2 id="title-${study.id}">${study.title}</h2>`);
    if (study.status === "Measured") {
      expect(report).toContain("<table>");
      expect(report).toContain("Compare two hosts");
      for (const gone of ['role="note"', "Diagnostic ·", 'class="provenance"']) expect(report).not.toContain(gone);
      for (const run of study.runs) expect(section("method")).toContain(`bench/hosts/runs/${run}`);
    }
    if (study.checks) expect(report.indexOf("Test method")).toBeGreaterThan(report.lastIndexOf("</table>"));
  }
  expect(section("method")).toContain("What this cannot show");
});

test("the publisher disclosure appears once, in the methodology", () => {
  expect(section("method")).toContain("<p>Built by Oya Browser, one of the hosts tested.</p>");
  expect(html.split("one of the hosts tested")).toHaveLength(2);
});

test("ranks and their limits are stated once, in the methodology", () => {
  for (const limit of ["Ranks describe this run. Ties share a rank.", "Account tiers are undisclosed", "with no retries"]) {
    expect(section("method")).toContain(limit);
  }
  expect(text.match(/Ranks describe this run/g)).toHaveLength(1);
});

test("the current script rankings and the full table precede historical attempts", () => {
  const report = section("script");
  const first = report.indexOf("<figure");
  const past = report.indexOf('class="panel interruption"');
  expect(first).toBeGreaterThan(-1);
  expect(past).toBeGreaterThan(report.lastIndexOf("</figure>"));
  expect(report.indexOf("</table>")).toBeGreaterThan(first);
  expect(past).toBeGreaterThan(report.indexOf("</table>"));
});

test("a host without the feature is listed with its reason, not left out", () => {
  expect(text).toContain("Steel exports an agent trace only.");
  expect(text).toContain("Kernel runs Playwright the customer supplies.");
});

test("nothing on the page calls a winner or singles out a host", () => {
  for (const word of [/fastest/i, /cheapest/i, /\bbest\b/i, /\bwinner\b/i, /\bwins?\b/i, /\branked #?\d/i]) {
    expect(text).not.toMatch(word);
  }
  expect(html).not.toContain("<mark");
  expect(html).not.toMatch(/<(tr|li) class=/);
});

test("the first run uses all 20 tasks and replay uses each host’s first-run passes", () => {
  const panel = section("native");
  const table = panel.split("<tbody>")[1].split("</tbody>")[0];
  for (const grade of ["11/12 (91.7%)", "6/9 (66.7%)", "0/9 (0%)"]) {
    expect(panel.split("</figure>")[1]).toContain(grade);
    expect(table).toContain(grade);
  }
  expect(table).not.toContain("with no saved workflow");
  for (const host of nativeStudy.hosts.filter((h) => !h.status)) {
    for (const key of ["firstPassed", "replayPassed", "firstTime", "replayTime", "firstMisses", "replayMisses"]) {
      expect(panel).toContain(host.cells[key].text);
    }
    expect(host.cells.firstPassed.text).toMatch(/\/20$/);
  }
});

test("the report uses plain punctuation in the browser title and table controls", () => {
  expect(metadata.title).toBe("BrowserWars | Agent browser and infrastructure benchmarks");
  expect([metadata.title, metadata.description, text].join(" ")).not.toMatch(/[\u2013\u2014]/);
});

test("the methodology says every study ran on one day from one declared runner", () => {
  expect(text).toContain("completed all 20 WebArena Verified 1.2.3 shopping_admin tasks in one run");
  const method = section("method");
  expect(method).toContain("ran on December 20, 2026 from one runner");
  expect(method).toContain("<code>gcp-us-central1</code>");
  expect(method).toContain("Oya’s cloud runs in the same Google Cloud region as this runner.");
  expect(text).not.toMatch(/December 1[468]|run again by itself/);
});

test("the methodology separates the requested Gemini ID from the version reported by shared calls", () => {
  const method = section("method");
  expect(method).toContain("Both agent studies requested <code>gemini-3.5-flash</code>");
  expect(method).toContain('href="https://aistudio.google.com/docs/changelog#10-08-2026"');
  expect(method).toContain("to <code>gemini-3.6-flash</code>");
  expect(method).toContain("all 62 passing attempts");
  expect(method).toContain("only to the shared step that reads the final answer");
  expect(method).toContain(`None of Anchor’s ${native.native.anchor.first.passed} passing runs saved a workflow for replay.`);
});

test("a measured zero keeps an empty track; a host with no number gets words and no track", () => {
  const metric = nativeStudy.metrics.find((m) => m.key === "replayPassed");
  const chart = renderToStaticMarkup(<Chart metric={metric} hosts={nativeStudy.hosts} />);
  expect(chart.match(/class="bar/g)).toHaveLength(2);
  expect(chart.match(/class="track"/g)).toHaveLength(3);
  expect(chart).toContain(">0/9 (0%)<");
  expect(chart).toContain(`width:${11 / 12 * 100}%`);
  expect(chart).not.toContain("width:100%");
  expect(chart.match(/>Not offered</g)).toHaveLength(2);
  expect(chart).toContain("Higher is better");
});

test("a card ranks hosts best first on its own metric, and a host with no number is listed last with no rank", () => {
  const metric = nativeStudy.metrics.find((m) => m.key === "replayPassed");
  const chart = renderToStaticMarkup(<Chart metric={metric} hosts={nativeStudy.hosts} />);
  expect(places(chart)).toEqual([["1", "Oya"], ["2", "Browserbase"], ["3", "Browser Use"], ["", "Anchor Browser"], ["", "Kernel"], ["", "Steel"]]);
});

test("a pass count is drawn against every task given, not against the largest host", () => {
  const metric = nativeStudy.metrics.find((m) => m.key === "firstPassed");
  const hosts = structuredClone(nativeStudy.hosts);
  hosts.find((h) => h.slug === "oya").cells.firstPassed = { value: 12, text: "12/20" };
  const chart = renderToStaticMarkup(<Chart metric={metric} hosts={hosts} />);
  expect(chart).toContain("width:60%");
  expect(chart).not.toContain("width:100%");
});

test("a partial cost is drawn as an outline, not a full bar", () => {
  const metric = scriptStudy.metrics.find((m) => m.key === "cost");
  const chart = renderToStaticMarkup(<Chart metric={metric} hosts={scriptStudy.hosts} />);
  const partial = scriptStudy.hosts.filter((h) => h.cells.cost.partial && h.cells.cost.value > 0);
  expect(chart.match(/class="bar partial"/g)).toHaveLength(partial.length);
  expect(chart).toContain(scriptStudy.hosts.find((h) => h.slug === "browser-use").cells.cost.text);
});

test("compare says what to do until two hosts are chosen, then shows both hosts' values", () => {
  const empty = renderToStaticMarkup(<Compare metrics={scriptStudy.metrics} hosts={scriptStudy.hosts} pair={["", ""]} pick={() => {}} />);
  expect(empty).toContain("Pick two hosts to see their numbers side by side.");
  const both = renderToStaticMarkup(<Compare metrics={scriptStudy.metrics} hosts={scriptStudy.hosts} pair={["oya", "steel"]} pick={() => {}} />);
  expect(both).toContain(scriptStudy.hosts.find((h) => h.slug === "oya").cells.handover.text);
  expect(both).toContain(scriptStudy.hosts.find((h) => h.slug === "steel").cells.handover.text);
});

test("the study index targets every named section in reading order with native hash links", () => {
  const index = html.split('aria-label="Study index"')[1].split("</nav>")[0];
  const ids = ["native", "baseline", "script", "compatibility", "persistence", "transfer", "idle", "concurrency", "method"];
  expect([...index.matchAll(/href="#([^"]+)"/g)].map((m) => m[1])).toEqual(ids);
  expect([...html.matchAll(/<section id="([^"]+)"/g)].map((m) => m[1])).toEqual(ids);
  expect(index.match(/aria-current="location"/g)).toHaveLength(1);
  for (const id of ids) {
    expect(section(id)).toContain(`aria-labelledby="title-${id}"`);
    expect(section(id)).toMatch(/tabindex="-1"/i);
  }
});

test("unrun methods explain the protocol without empty scores or comparisons", () => {
  for (const plan of catalogue().filter((s) => s.status !== "Measured")) {
    const panel = section(plan.id);
    expect(panel).toContain("How this test works");
    expect(panel).not.toMatch(/<table|<figure|Compare two hosts/);
  }
});

test("the native comparison and table keep standalone demonstrations outside N+1", () => {
  const pick = renderToStaticMarkup(<Compare metrics={nativeStudy.metrics} hosts={nativeStudy.hosts}
    pair={["anchor", "oya"]} pick={() => {}} />);
  expect(pick).toContain(`<dt>First run passed</dt><dd>${native.native.anchor.first.passed}/20</dd>`);
  expect(pick).toContain(nativeStudy.hosts.find((h) => h.slug === "oya").cells.firstPassed.text);
  const row = section("native").split("<tbody>")[1].split("Anchor Browser</th>")[1].split("</tr>")[0];
  for (const label of ["No workflow saved", "No paired replays for 9 passes", "No paired replays"]) {
    expect(pick).toContain(`<dd>${label}</dd>`);
    expect(row).toContain(`<td>${label}</td>`);
  }
  expect(pick).toContain("<dt>N+1 replay pass rate</dt><dd>No paired replays for 9 passes</dd><dd>11/12 (91.7%)</dd>");
  expect(pick).toContain("<dt>Replay misses</dt><dd>No paired replays</dd><dd>1</dd>");
  expect(row + pick).not.toMatch(/Pilot|15\.676 s|0\/9|Not measured/);
  expect(html).not.toContain("no integration for Anchor Browser");
  expect(html).not.toContain("Not offered. Anchor Browser");
});

test("Anchor has a first-run rank, no replay rank and independent same-script results", () => {
  const cards = section("native").split('<figure class="chart">').slice(1);
  expect(cards).toHaveLength(2);
  const [first, replay] = cards.map((card) => card.split('data-host="anchor"')[1].split("</li>")[0]);
  expect(first).toContain("Rank ");
  expect(first).toContain(`>${native.native.anchor.first.passed}/20<`);
  expect(replay).toContain('class="val none">No paired replays for 9 passes</span>');
  expect(cards[1]).toContain("verified zero model calls during navigation");
  expect(cards[1]).toContain("Gemini reads the answer afterward.");
  expect(replay).not.toMatch(/Rank |class="bar"/);
  expect(section("method")).toContain("Anchor Browser ran the same tasks in the same run with");
  expect(section("method")).toContain("saved a workflow for replay");
  const anchor = scriptStudy.hosts.find((h) => h.slug === "anchor");
  expect(anchor.cells.passed.text).toBe("6/6");
  expect(section("script")).toContain(anchor.cells.handover.text);
});

test("the Automation Tasks pilot follows the native table without changing its ranks or inferring model calls", () => {
  const panel = section("native");
  const start = panel.indexOf('class="panel automation"');
  expect(start).toBeGreaterThan(panel.lastIndexOf("</table>"));
  const pilot = panel.slice(start).split("</article>")[0];
  expect(pilot).toContain("Anchor Automation Tasks · Task 344");
  expect(pilot).toContain("Excluded from N+1");
  expect(pilot).not.toMatch(/Rank |class="bar"|<button/);
  const [, session, demo] = pilot.split('class="automation-trial"');
  expect(session).toContain("Existing session");
  expect(session).toContain("Passed · 24.456 s");
  expect(session).toContain("Failed · 61.576 s");
  expect(session).toContain("Not attempted");
  expect(session).not.toContain("Navigation model calls");
  expect(demo).toContain("Recorded demonstration");
  expect(demo).toContain("Passed · 28.722 s");
  expect(demo).toContain("Ready · 29.966 s");
  expect(demo).toContain("Passed · 15.676 s");
  expect(demo).toContain("Planned AI steps</dt><dd>0</dd>");
  expect(demo).toContain("Reported agent steps</dt><dd>0</dd>");
  expect(demo).toContain("Navigation model calls</dt><dd>Not reported</dd>");
  for (const { run, day } of pilots) expect(section("method")).toContain(`${day} <code>bench/hosts/runs/${run}</code>`);
});

test("shared agent orders each card independently and shows all six 2,240-token observations tied for first", () => {
  const panel = section("baseline");
  const card = (title) => panel.split(`<h3>${title}</h3>`)[1].split("</figure>")[0];
  expect(places(card("Startup"))[0]).toEqual(["1", "Browser Use"]);
  expect(places(card("Completion"))[0]).toEqual(["1", "Kernel"]);
  expect(places(card("Output tokens"))[0]).toEqual(["1", "Browser Use"]);
  expect(card("Input tokens").match(/>2,240</g)).toHaveLength(6);
  expect(places(card("Input tokens")).map(([rank]) => rank)).toEqual(["1", "1", "1", "1", "1", "1"]);
  expect(panel).not.toContain("No ranks.");
  expect(panel).toContain("task 41 once");
});

test("every current metric card ranks its measured hosts, including billed time with minimums", () => {
  const charts = html.split('<figure class="chart">').slice(1).map((part) => part.split("</figure>")[0]);
  expect(charts).toHaveLength(18);
  for (const chart of charts) {
    expect(chart).not.toContain("Unranked");
    expect(places(chart)[0][0]).toBe("1");
  }
  const billed = charts.find((chart) => chart.includes("<h3>Billed</h3>"));
  expect(billed).toContain("Billing minimums");
  expect(places(billed)[0]).toEqual(["1", "Kernel"]);
  expect(places(billed).slice(-2)).toEqual([["5", "Anchor Browser"], ["5", "Browser Use"]]);
});

test("the public report omits archived workflow reuse and keeps native replay intact", () => {
  expect(html).not.toMatch(/workflow reuse|#reuse|id="reuse"|Matched pairs|Workflows saved/i);
  expect(metadata.description).not.toMatch(/workflow reuse/i);
  for (const run of RUNS.reuse) expect(html).not.toContain(run);
  expect(text).toContain("For N+1, the denominator is that host’s first-run passes.");
  expect(text).toContain("a cache hit with zero input and output tokens.");
  expect(text).toContain("After browser navigation ends, Gemini reads the final page for the grader.");
});

test("the interrupted run shows Anchor separately with no sort controls or ranks", () => {
  const report = html.split('class="panel interruption"')[1].split("</article>")[0];
  for (const item of ["30/36 attempts", "Anchor Browser", "5/5", "4/5", "2,079.5 ms", "$0.010833 partial",
    "20261215T170233393763Z", "4 rounds all six hosts passed"]) expect(report).toContain(item);
  expect(report).not.toMatch(/<button|class="rank"|<figure/);
  const earlier = html.split('class="panel interruption"')[2].split("</article>")[0];
  expect(report).toContain("started. Pass counts");
  expect(earlier).toContain("attempts. Pass counts");
  expect(earlier).toContain("24/36 attempts");
  expect(earlier).toContain("20261215T154043032167Z");
  expect(earlier).not.toMatch(/<button|class="rank"|<figure|Kernel’s dashboard/);
});

test("the main script and each earlier interruption render the date of their own evidence", () => {
  const panel = section("script");
  expect(panel).toContain(`dateTime="${scriptStudy.day}"`);
  for (const [i, history] of scriptStudy.interrupted.entries()) {
    const disclosure = panel.split('class="panel interruption"')[i + 1].split("</article>")[0];
    expect(disclosure).toContain("Dec 15, 2026 · Interrupted");
    expect(disclosure).toContain(history.source);
  }
});

test("the comparison and row agree for each measured Oya and Browser Use timing", () => {
  for (const study of catalogue().filter((entry) => entry.status === "Measured")) {
    const pair = ["oya", "browser-use"];
    const comparison = renderToStaticMarkup(<Compare metrics={study.metrics} hosts={study.hosts} pair={pair} pick={() => {}} />);
    const panel = section(study.id);
    for (const metric of study.metrics.filter((item) => item.unit === "ms")) {
      const values = pair.map((slug) => study.hosts.find((host) => host.slug === slug).cells[metric.key].text);
      expect(comparison).toContain(`<dt>${metric.label}</dt><dd>${values[0]}</dd><dd>${values[1]}</dd>`);
      for (const value of values) expect(panel.split("All numbers").at(-1)).toContain(value);
    }
  }
});
