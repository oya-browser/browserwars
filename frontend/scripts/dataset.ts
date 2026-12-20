// Export only fields already visible in the public report. No directory or environment discovery.
import { mkdir, writeFile } from "node:fs/promises";
import { anchorEvidence, catalogue, OYA_RERUN, ranked, RUNS, type HostRow, type Metric, type Study } from "../app/results";
import { HOME } from "../app/discovery";

const OUTPUT = new URL("../../data/", import.meta.url);
const MILLISECONDS_PER_SECOND = 1_000;
const DATES = anchorEvidence.sources.map(source => source.day).sort();
const INDENT = 2;
const PUBLISHER = "Oya Browser publishes BrowserWars and is one of the hosts tested.";

function dates(study: Study, host: HostRow) {
  const anchor = study.id === "native" && host.slug === "anchor";
  const rerun = host.slug === "oya" && study.runs.some((run) => RUNS.reruns.includes(run));
  return {
    observed_from: anchor ? DATES[0] : rerun ? OYA_RERUN.day : study.day,
    observed_to: anchor ? DATES.at(-1) : rerun ? OYA_RERUN.day : study.day,
  };
}

function score(text: string) {
  const counts = /^(\d+)\/(\d+)(?:\s|$)/.exec(text);
  return { numerator: counts?.[1] ?? null, denominator: counts?.[2] ?? null };
}

function observation(study: Study, host: HostRow, metric: Metric) {
  const cell = host.cells[metric.key];
  const display = host.status ?? cell.text;
  // The report sorts billed duration in milliseconds but labels the column in seconds.
  const seconds = study.id === "script" && metric.key === "billed" && cell.value != null;
  return {
    display, value: seconds ? cell.value! / MILLISECONDS_PER_SECOND : cell.value,
    unit: metric.unit, ...score(display), partial: cell.partial ?? false,
    note: host.note ?? (cell.value === null ? display : ""),
  };
}

/** Rank only the measurements the report compares, preserving ties and nulls. */
export function measurements(studies: Study[]) {
  return studies.flatMap(study => study.metrics.flatMap(metric =>
    ranked(metric.key, metric.direction, study.hosts).map(({ host, rank }) => ({
      study: study.id, ...dates(study, host), host: host.name, metric: metric.key, label: metric.label,
      ...observation(study, host, metric), direction: metric.direction, rank,
      source: `${HOME}#${study.id}`,
    }))));
}

/** CSV quotes alone do not prevent formulas when a reader opens the file in a spreadsheet. */
export function csvField(value: unknown) {
  if (typeof value === "string" && /^\s*[=+@-]/.test(value)) throw new Error("Unsafe spreadsheet value");
  const text = String(value ?? "");
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

function csv(studies: Study[]) {
  const rows = measurements(studies);
  if (!rows.length) throw new Error("No published measurements");
  const fields = [Object.keys(rows[0]), ...rows.map(row => Object.values(row))];
  return fields.map(line => line.map(csvField).join(",")).join("\n") + "\n";
}

function describe(study: Study) {
  return {
    id: study.id, title: study.title, group: study.group, day: study.day,
    method: study.intro, limitations: study.caveat, checks: study.checks, runs: study.runs,
    source: `${HOME}#${study.id}`,
    metrics: study.metrics.map(({ key, label, define, direction, unit }) => ({ key, label, define, direction, unit })),
  };
}

function histories(study: Study) {
  return (study.interrupted ?? []).map(({ day, source, attempts, shared, scheduled, reason, hosts }) => ({
    study: study.id, day, source, attempts, shared, scheduled, reason,
    rows: hosts.map(host => ({
      host: host.name, values: Object.fromEntries(study.metrics.map(m => [m.key, host.cells[m.key].text])),
    })),
  }));
}

function trials(study: Study) {
  return (study.automation?.trials ?? []).map(({ source, day, route, first, generation, replay, usage }) => ({
    study: study.id, task: study.automation?.task, source, day, route, first, generation, replay,
    usage: usage && { planned: usage.planned, steps: usage.steps, calls: usage.calls },
  }));
}

function json(data: object) {
  return JSON.stringify(data, null, INDENT) + "\n";
}

/** Generate the versioned snapshot and separate unranked evidence through the same pure path as CI. */
export function publicFiles() {
  const studies = catalogue().filter(study => study.status === "Measured");
  return {
    "measurements.csv": csv(studies),
    "studies.json": json({
      publisher: PUBLISHER, method: `${HOME}#method`, studies: studies.map(describe),
      anchorFirstRuns: anchorEvidence.sources.map(({ run, day, tasks }) => ({ run, day, attempts: tasks.length })),
    }),
    "supplements.json": json({
      publisher: PUBLISHER, excludedFromRankings: true,
      interrupted: studies.flatMap(histories), anchorAutomation: studies.flatMap(trials),
    }),
  };
}

if (import.meta.main) {
  const files = publicFiles();
  await mkdir(OUTPUT, { recursive: true });
  for (const [name, body] of Object.entries(files)) await writeFile(new URL(name, OUTPUT), body);
}
