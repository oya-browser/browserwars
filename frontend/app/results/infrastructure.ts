// Map complete infrastructure evidence to display cells. A missing measurement never becomes a score.
import { millis } from "./format";
import { evidenceDay, placementNote } from "./evidence";
import { coverHosts, NAMES } from "./hosts";
import type { Cell, Entry, Metric, Plan, Study } from "./types";

type Attempt = {
  provider: string; outcome: string; cleanup_failed: boolean;
  metrics?: Record<string, boolean | number | null>;
};

/** Only complete reports are eligible. Source IDs identify the private folders used for parity checks. */
export type Evidence = {
  complete: boolean; attempts: Attempt[];
  plan: { study: string; providers: string[]; protocol: string; plan_label: string | null; settings: object };
};

const protocols: Record<string, Record<string, unknown> & { sessions?: number }> = {
  compatibility: { checks: ["form", "frame", "shadow"] }, persistence: { save_seconds: 10, sessions: 2 },
  transfer: { bytes: 65536 }, idle: { idle_seconds: 60 }, concurrency: { sessions: 2 },
};

const check = (key: string, label: string, define: string): Metric =>
  ({ key, label, define, direction: "none", chart: false, unit: "" });
const timing = (key: string, label: string, define: string): Metric =>
  ({ key, label, define, direction: "lower", chart: true, unit: "ms" });

const definitions: Record<string, Metric[]> = {
  compatibility: [
    check("form", "Form", "The submitted text appeared in the output."),
    check("frame", "Nested frame", "Clicking the button inside the frame changed its label."),
    check("shadow", "Shadow DOM", "The control inside the shadow root responded to a click."),
  ],
  persistence: [
    check("cookie", "Cookie", "The saved cookie matched after reopening the provider profile."),
    check("storage", "Local storage", "The stored value matched after reopening the provider profile."),
  ],
  transfer: [
    check("upload_intact", "Upload intact", "The file in the browser matched the original SHA-256 digest."),
    check("download_intact", "Return intact", "The bytes read back over CDP matched the original SHA-256 digest."),
    timing("upload_ms", "Upload", "Time to set the 64 KiB file on the page over CDP."),
    timing("download_ms", "Read back", "Time to retrieve the bytes over CDP, including decoding. No vendor file API."),
  ],
  idle: [
    check("alive", "Responded", "One successful command after 60 seconds without commands."),
    timing("response_ms", "Response time", "Elapsed time for the first successful command after the idle interval."),
  ],
};

const requires: Record<string, string> = {
  upload_ms: "upload_intact", download_ms: "download_intact", response_ms: "alive",
};
const words = (text: string): Cell => ({ value: null, text });

function cell(attempt: Attempt, metric: Metric): Cell {
  if (attempt.outcome !== "measured") return words(attempt.outcome === "timeout" ? "Timed out" : "Unavailable");
  const value = attempt.metrics?.[metric.key];
  if (metric.chart) {
    if (attempt.metrics?.[requires[metric.key]] === false) return words("Failed");
    if (attempt.metrics?.[requires[metric.key]] !== true || typeof value !== "number" || value < 0) return words("Unmeasured");
    return { value, text: millis(value) };
  }
  if (typeof value !== "boolean") return words("Unmeasured");
  return words(value ? "Pass" : "Fail");
}

function valid(id: string, { complete, plan, attempts }: Evidence) {
  const expected = Object.keys(NAMES);
  const clean = attempts.filter((a) => a.cleanup_failed === false &&
    ["measured", "timeout", "unavailable"].includes(a.outcome)).map((a) => a.provider);
  return complete && plan.study === id && plan.protocol === "browserwars-infra/1" &&
    JSON.stringify(plan.settings) === JSON.stringify(protocols[id]) &&
    [plan.providers, clean].every((list) => list.length === expected.length && expected.every((s) => list.includes(s))) &&
    attempts.length === expected.length;
}

/** Whether a single-host rerun followed this study's protocol and measured cleanly. Anything else keeps the original row. */
export function sameProtocol(id: string, { complete, plan, attempts: [a] }: Evidence) {
  return complete && plan.study === id && plan.protocol === "browserwars-infra/1" &&
    JSON.stringify(plan.settings) === JSON.stringify(protocols[id]) &&
    a?.outcome === "measured" && a.cleanup_failed === false;
}

/**
 * An interrupted run keeps its protocol and never contributes partial ranks.
 * `rerun` names a later folder some rows came from and the sentence that dates it, so the study never shows
 * rows from two days under one date.
 */
export function measured(plan: Plan, run: string, evidence: Evidence, rerun?: { run: string; note: string }): Entry {
  if (!valid(plan.id, evidence)) return { ...plan, status: "Interrupted" };
  const checks = definitions[plan.id];
  const metrics = checks.some((m) => m.chart) ? checks : [coverage(checks), ...checks];
  const day = evidenceDay(run);
  const note = rerun ? ` ${rerun.note}` : "";
  const report: Study = {
    ...plan, status: "Measured", day, metrics, runs: rerun ? [run, rerun.run] : [run], intro: `${plan.intro}${note}`,
    caveat: "Diagnostic · One observation per host across six hosts. No retries. Provider regions are unverified." +
      note + placementNote(rerun?.run ?? run, protocols[plan.id].sessions ?? 1),
    hosts: evidence.attempts.map((a) => {
      const cells = Object.fromEntries(checks.map((m) => [m.key, cell(a, m)]));
      if (metrics.length !== checks.length) cells.passed = passed(a, Object.values(cells));
      return { slug: a.provider, name: NAMES[a.provider], cells };
    }),
  };
  return coverHosts(report);
}

function coverage(checks: Metric[]): Metric {
  return { key: "passed", label: "Checks passed", unit: "checks", direction: "higher", chart: true,
    max: checks.length, define: "One attempt per check. See the individual outcomes in the table." };
}

function passed(attempt: Attempt, cells: Cell[]): Cell {
  if (attempt.outcome !== "measured") return cells[0];
  if (cells.some((c) => c.text === "Unmeasured")) return words("Incomplete");
  const value = cells.filter((c) => c.text === "Pass").length;
  return { value, text: `${value}/${cells.length}` };
}
