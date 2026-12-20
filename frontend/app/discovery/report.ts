// Publish only the catalogue's formatted rows and explicit evidence fields. Raw attempts stay private.
import {
  agentModelEvidence, alphabetical, anchorAttempts, anchorEvidence, anchorInterruption, catalogue, DOCS_READ, NAMES,
  ranked, TASKS, type Entry, type HostRow, type Study,
} from "../results";
import { BRAND, HOME, PUBLIC_CACHE, SECTION, studyLink } from "./constants";

const introduction = [
  `# ${BRAND}`,
  "> BrowserWars compares agent browsers and browser infrastructure. Coverage varies by study. Oya Browser publishes this report and is one of the hosts tested.",
  `Hosts in the report include ${alphabetical(Object.keys(NAMES)).map(id => NAMES[id]).join(", ")}.`,
  `[Benchmark report](${HOME}) · [Methodology](${HOME}${SECTION.method})`,
];

/** Each link targets a real heading. A planned test must never look like a published score. */
function index(entries: Entry[]) {
  const links = entries.map(entry => {
    const status = entry.status === "Measured" ? entry.day : entry.status;
    return `- [${entry.title}](${studyLink(entry.id)}) (${status}). ${entry.intro}`;
  });
  return [
    ...introduction, "## Studies", links.join("\n"), "## Sources",
    `- [Full benchmark report](${HOME}${SECTION.report}) with tables, evidence and limitations.\n` +
    `- [Study feed](${HOME}${SECTION.feed}) for published measurements.`,
  ];
}

function cell(value: string) {
  return value.replaceAll("|", "\\|").replaceAll("\n", "<br>");
}

/** Preserve the page's units and denominators, including text-only rows and measured zeroes. */
function table(study: Study, hosts: HostRow[]) {
  const header = ["Host", ...study.metrics.map(metric => metric.label)];
  const rows = hosts.map(host => {
    const missing = `${host.status}. ${host.note ?? ""}`.trim();
    return [host.name, ...study.metrics.map((metric, index) => {
      if (!host.status) return host.cells[metric.key].text;
      return index === 0 ? missing : host.status;
    })];
  });
  return [header, header.map(() => "---"), ...rows].map(row => `| ${row.map(cell).join(" | ")} |`).join("\n");
}

/** A tied rank is local to one measured metric. Never rank unsupported hosts or historical schedules. */
function definitions(study: Study) {
  return study.metrics.map(metric => {
    const places = ranked(metric.key, metric.direction, study.hosts)
      .filter(row => row.rank !== null).map(row => `${row.rank}. ${row.host.name}`);
    const order = places.length ? ` Ranks (${metric.direction} is better) · ${places.join(", ")}.` : "";
    return `- ${metric.label}. ${metric.define}${order}`;
  }).join("\n");
}

function anchorNotes(study: Study) {
  const evidence = anchorEvidence.sources.map(({ day, tasks, run, interruption }) =>
    `- ${day} · ${tasks.length} first runs · ${run}` +
    (interruption ? `. ${anchorInterruption(interruption)}. Excluded from scoring.` : ""));
  const models = Object.entries(anchorEvidence.agent_models).map(([name, count]) =>
    `${name} in ${count} of ${anchorAttempts} attempts`);
  return [
    "### Anchor Browser",
    `Anchor reported ${models.join(", ")} for navigation. The answer reader reported ${anchorEvidence.extraction_model} for ${anchorEvidence.first.passed} passes. No paired replays were recorded.`,
    evidence.join("\n"),
    ...separateTrials(study.automation),
  ];
}

function separateTrials(pilot: Study["automation"]) {
  if (!pilot) return [];
  const rows = pilot.trials.map(({ route, day, first, generation, replay, usage, source }) =>
    `- ${route} · ${day} · ${source}. First run ${first}. Workflow generation ${generation}. Fresh session replay ${replay}.` +
    (usage ? ` Planned AI steps ${usage.planned}. Agent steps ${usage.steps}. Navigation model calls ${usage.calls}.` : ""));
  return [
    `### Separate Anchor Automation Tasks test for task ${pilot.task} (excluded from N+1)`,
    "Neither session used a first run from the ranked study. AI fallback was off. Zero reported agent steps alone cannot establish zero navigation model calls.",
    rows.join("\n"),
  ];
}

function histories(study: Study) {
  return (study.interrupted ?? []).flatMap(previous => [
    `### Interrupted on ${previous.day} (excluded from rankings)`,
    `${previous.attempts}/${previous.scheduled} attempts · ${previous.shared} shared rounds · ${previous.source}. ${previous.reason}`,
    table(study, previous.hosts),
  ]);
}

function section(entry: Entry) {
  const heading = `## [${entry.title}](${studyLink(entry.id)})`;
  const checks = (entry.checks ?? []).map(step => `- ${step}`).join("\n");
  if (entry.status !== "Measured") return [heading, entry.status, entry.intro, checks];
  return [
    heading, `${entry.group} · ${entry.day} · ${entry.status}`, entry.intro, entry.caveat,
    table(entry, entry.hosts), "### Metric definitions and ranks", definitions(entry),
    `Evidence IDs · ${entry.runs.join(", ")}`, checks,
    ...(entry.id === "native" ? anchorNotes(entry) : []), ...histories(entry),
  ];
}

function methodology() {
  const model = agentModelEvidence();
  return [
    `## [Methodology and limitations](${HOME}${SECTION.method})`,
    "### What counts as a model-free replay?",
    `The own-agent study used ${TASKS} WebArena Verified 1.2.3 shopping_admin tasks and the official grader. Each first-run pass gets one fresh signed-in session to repeat the task with a saved workflow. Failed first runs are excluded from the denominator. An unpaired result receives no rank.`,
    "Navigation must use zero model calls. Oya checks requests and fallback, Browser Use stops on any model call, and Browserbase requires a Stagehand cache hit with zero input and output tokens. Gemini reads the final answer afterward. Its call counts toward elapsed time and is excluded from the navigation count.",
    model && `The original shared-agent and own-agent studies and Oya’s later rerun requested ${model.requested}. The API reported ${model.reported} for ${model.passed} passing attempts. In the own-agent study this applies only to answer extraction.`,
    "### How should the measurements be compared?",
    "Ranks describe one metric in one study. Ties share a rank. Provider regions are unverified, so timings include network distance. A single round per task limits precision. Native medians cover different sets of successful tasks. Costs use estimated public list rates.",
    `Not measured means the host was outside the run or the metric could not be verified. Not offered reflects vendor documentation read on ${DOCS_READ}.`,
  ];
}

/** Serve the aliases from a single representation and identify the HTML source for crawlers. */
export function textResponse(kind: "index" | "full") {
  const entries = catalogue();
  const blocks = kind === "index" ? index(entries) : [...introduction, ...methodology(), ...entries.flatMap(section)];
  return new Response(blocks.filter(Boolean).join("\n\n") + "\n", {
    headers: {
      "Content-Type": "text/plain; charset=utf-8", "Cache-Control": PUBLIC_CACHE,
      Link: `<${HOME}>; rel="canonical"`,
    },
  });
}
