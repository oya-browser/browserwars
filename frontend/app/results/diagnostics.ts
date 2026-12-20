// The archived shared-agent and workflow runs have separate denominators and matching rules.
import baseline from "./baseline.json";
import reuse from "./reuse.json";
import { alphabetical, coverHosts, NAMES } from "./hosts";
import { count, millis } from "./format";
import { evidenceDay, placementNote } from "./evidence";
import type { Cell, Metric, Study } from "./types";

/** Only aggregate fields from these reports are public. Attempts may carry private trace details. */
export const ARCHIVE = { baseline: ["20261220T221634808526Z"], reuse: ["20261216T210806028489Z"] };
const SPEED_DIGITS = 2;
const ATTEMPTS_PER_BLOCK = 3;
const SHARED_ATTEMPTS = 1;
const text = (text: string): Cell => ({ text, value: null });
const field = (key: string, label: string, define: string): Metric =>
  ({ key, label, define, chart: false, unit: "", direction: "none" });
const measured = (value: number | null, format: (n: number | null) => string): Cell =>
  ({ value, text: format(value) });

type Pair = { speedup: number; task: number; round: number };

/** Never promote just one round to represent a host's entire workflow history. */
export function pairDetails(pairs: Pair[]) {
  return pairs.map((p) => `${p.speedup.toFixed(SPEED_DIGITS)}× (task ${p.task}, round ${p.round})`).join("\n") || "No matched pair";
}

/** Rank observations only when the same task passed on every host in the scheduled run. */
function shared({ providers, exclusions }: typeof baseline): Study {
  const rows = Object.values(providers);
  const matched = !exclusions.includes("incomplete schedule") && rows.length === Object.keys(NAMES).length &&
    rows.every((p) => p.attempts === SHARED_ATTEMPTS && p.passed === p.attempts && p.matched_successes === p.attempts);
  const observation = (key: string, label: string, unit: string, define: string): Metric =>
    ({ key, label, define, chart: true, unit, direction: matched ? "lower" : "none" });
  const passed = rows.reduce((n, p) => n + p.passed, 0);
  const attempts = rows.reduce((n, p) => n + p.attempts, 0);
  return {
    id: "baseline", group: "Agent browsers", status: "Measured", day: evidenceDay(ARCHIVE.baseline[0]), label: "Shared agent",
    title: "Shared agent", runs: ARCHIVE.baseline,
    intro: `One agent attempted WebArena task 41 once per host. ${passed} of ${attempts} attempts passed. Timings cover only rounds every host passed. Input tokens match on every host because the agent made one model call with the same prompt and page.`,
    caveat: "Diagnostic · Provider regions are unverified. Browser builds and starting states differ or are missing." +
      placementNote(ARCHIVE.baseline[0], providers.oya.attempts),
    metrics: [
      field("passed", "Passed", "Graded successes out of all attempts."),
      observation("startup", "Startup", "ms", "Session start through sign-in, before the first agent observation."),
      observation("completion", "Completion", "ms", "Time from the first observation through the final answer. Excludes grading."),
      observation("input", "Input tokens", "tokens", "Model input for this attempt."),
      observation("output", "Output tokens", "tokens", "Model output for this attempt."),
      field("total", "Total tokens", "Input and output tokens for this attempt."),
    ],
    hosts: alphabetical(Object.keys(providers)).map((slug) => {
      const p = providers[slug as keyof typeof providers];
      return { slug, name: NAMES[slug], cells: {
        passed: text(`${p.passed}/${p.attempts}`), startup: measured(p.startup_ms, millis),
        completion: measured(p.completion_ms, millis), input: measured(p.input_tokens, count),
        output: measured(p.output_tokens, count), total: text(count(p.total_tokens)),
      } };
    }),
  };
}

/** Compare counts across equal schedules. A speedup always belongs to a single host and round. */
function workflows({ providers, exclusions }: typeof reuse): Study {
  const limits = exclusions.map((issue) => issue === "cleanup or usage incomplete"
    ? "incomplete usage or cleanup records, including skipped attempts" : issue);
  const complete = !exclusions.includes("incomplete schedule");
  const rows = Object.values(providers);
  const blocksPerHost = Math.max(...rows.map((p) => p.blocks));
  const comparable = complete && blocksPerHost > 0 && rows.every((p) => p.blocks === blocksPerHost);
  const blockMetric = (key: string, label: string, define: string): Metric =>
    ({ key, label, define, unit: "blocks", chart: true, direction: comparable ? "higher" : "none", max: blocksPerHost });
  return {
    id: "reuse", group: "Agent browsers", status: "Measured", day: evidenceDay(ARCHIVE.reuse[0]), label: "Workflow reuse",
    title: "Workflow reuse", runs: ARCHIVE.reuse,
    intro: "Tasks 209 and 344, two rounds each. Each block starts with a learning run, then compares a fresh attempt with a saved workflow.",
    caveat: `Diagnostic · ${limits.join(", ")}. Pairs compare attempts on the same host.` +
      placementNote(ARCHIVE.reuse[0], providers.oya.blocks * ATTEMPTS_PER_BLOCK - providers.oya.skipped),
    metrics: [
      blockMetric("saved", "Workflows saved", "Blocks where the learning run saved a workflow."),
      blockMetric("matched", "Matched pairs", "Blocks with three passes, complete records and matching conditions."),
      field("passed", "Passed", "Successful learning, fresh and replay attempts out of all attempts started. Skips are separate."),
      field("speed", "Matched speedup", "Fresh time divided by replay time in the same block. Excludes learning time."),
      field("mechanism", "Method", "The workflow implementation tested on this host."),
      field("completed", "Completed", "Replays that finished or hit a cache, regardless of grading."),
      field("skipped", "Skipped", "Attempts skipped within the blocks."),
      field("failed", "Failed", "Attempts that did not pass, excluding skipped attempts."),
    ],
    hosts: alphabetical(Object.keys(providers)).map((slug) => {
      const p = providers[slug as keyof typeof providers];
      const started = p.blocks * ATTEMPTS_PER_BLOCK - p.skipped;
      const blocks = (value: number) => ({ value, text: `${value}/${p.blocks}` });
      return { slug, name: NAMES[slug], cells: {
        saved: blocks(p.saved), matched: blocks(p.matched), mechanism: text(p.mechanism),
        passed: text(complete && started ? `${started - p.failures}/${started}` : "Unmeasured"),
        speed: text(pairDetails(p.pairs)),
        completed: text(count(p.completed)), failed: text(count(p.failures)), skipped: text(count(p.skipped)),
      } };
    }),
  };
}

/** Preserve each run's own units and caveats when combining the navigation. */
export const diagnostics = (sharedRun = baseline, workflowRun = reuse) =>
  [shared(sharedRun), workflows(workflowRun)].map(coverHosts);
