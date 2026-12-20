// Published studies, read from unchanged copies of their evidence summaries, as metrics per host.
import native from "./native.json";
import oyaRerun from "./oya-rerun.json";
import anchor from "./anchor-native.json";
import automation from "./anchor-automation.json";
import { automationPilot } from "./automation";
import { FULL_RATE, replayRate, type Replay } from "./replay";
import baseline from "./baseline.json";
import script from "./script.json";
import earlier from "./script-earlier.json";
import interrupted from "./script-interrupted.json";
import { count, millis, misses, seconds, tokens, usd } from "./format";
import type { Cell, Entry, HostRow, Metric, Study } from "./types";

import { alphabetical, coverHosts, NAMES } from "./hosts";
import { diagnostics, ARCHIVE } from "./diagnostics";
import { completeAnchor, completeScript, evidenceDay, placementNote, verifiedAgentModel } from "./evidence";
import { infrastructure } from "./snapshots";
import { OYA_RELEASE, RERUN_IDS, SCRIPT_RERUN, oyaScript, rerunNote as dated } from "./rerun";
export * from "./client";
export { alphabetical, NAMES } from "./hosts";
export { completeScript } from "./evidence";
export { anchor as anchorEvidence };

/** Only an explicit billing rejection supports attributing a startup failure to billing. */
export function anchorInterruption({ outcome, task }: NonNullable<typeof anchor.sources[number]["interruption"]>) {
  return outcome === "anchor_start_http_402"
    ? `Billing blocked startup for task ${task}`
    : `Startup failed for task ${task}`;
}

/**
 * Public summaries come from the listed folders under bench/hosts/runs.
 * The native aggregator retains every completed task without exposing private attempts.
 */
export const RUNS = { ...ARCHIVE, native: native.runs, rerun: oyaRerun.runs, reruns: [...oyaRerun.runs, ...RERUN_IDS], scriptRerun: [SCRIPT_RERUN], script: ["20261216T200348532213Z"], interrupted: ["20261215T170233393763Z"], earlier: ["20261215T154043032167Z"] };

/** Count graded passes across the two verified studies without exposing individual attempt records. */
export function agentModelEvidence() {
  const model = verifiedAgentModel(RUNS);
  if (!model) return null;
  const own = Object.values({ ...native.native, oya: oyaRerun.native.oya }).reduce((total, h) => total + h.first.passed + (h.replay.passed ?? 0), 0);
  const shared = Object.values(baseline.providers).reduce((total, h) => total + h.passed, 0);
  return { ...model, passed: own + shared };
}

/** Tasks each own agent was given. Pass counts are out of this, and their bars are a share of it. */
export const TASKS = native.tasks.length;

/** The day the own-agents runs were planned, and the seconds each run was allowed, as the evidence records them. */
export const NATIVE_DAY = native.day;
export const TIMEOUT_S = native.timeout_s;

/** Scheduled rounds per provider, including unsuccessful attempts. */
export const ROUNDS = script.rounds;

/** The date of the public list rates the script study priced its runs at, as the evidence records it. */
export const RATES_DATED = script.rates.as_of;

/** When the vendor docs behind "not offered" were read; a later read may change it. */
export const DOCS_READ = "2026-12-13";

/** Why a host has no native row, from bench/hosts/constants.py NATIVE_NOT_OFFERED. */
const NOT_OFFERED: Record<string, string> = {
  steel: "Steel exports an agent trace only.",
  kernel: "Kernel runs Playwright the customer supplies.",
};

/** One arm of the merged summary: how many tasks passed, why the rest did not, and medians over the passes. */
type Arm = { passed: number; misses: Record<string, number>; completion_ms: number | null };
type NativeHost = {
  mechanism: string | null;
  first: Arm & { input: number | null; output: number | null };
  replay: (Replay & { completion_ms: number | null }) | null;
};
type ScriptHost = {
  attempts: number; passed: number; partial: boolean;
  handover_ms: number | null; ready_ms: number | null; script_ms: number | null;
  roundtrip_ms: number | null; usd: number | null; bill_ms: number | null;
};

const anchorPilot = automationPilot(automation);
/**
 * Oya's rows come from a later run of Oya alone, after a release that changed its results. The other hosts were
 * not run again, so the report says which day and release each side is from wherever the numbers appear.
 */
export const OYA_RERUN = { run: oyaRerun.runs[0], day: oyaRerun.day, release: OYA_RELEASE };
if (oyaRerun.runs.length !== 1 || oyaRerun.rounds !== native.rounds || oyaRerun.timeout_s !== native.timeout_s ||
    oyaRerun.discarded.length || String(oyaRerun.tasks) !== String(native.tasks)) {
  throw new Error("The Oya rerun must cover the same tasks, rounds and time limit as the original native study.");
}
const rerunNote = dated(OYA_RERUN.run, native.day, `, on the same ${native.tasks.length} tasks`);
const hosts: Record<string, NativeHost> = {
  ...native.native,
  oya: oyaRerun.native.oya,
  anchor: { mechanism: "No workflow saved", first: anchor.first, replay: anchor.replay },
};
const anchorSample = completeAnchor(anchor, native, verifiedAgentModel(RUNS));
if (!anchorSample) throw new Error("Anchor first runs must match the original native study.");
/** Only sessions that reached the agent contribute to the denominator and model disclosure. */
export const anchorAttempts = anchorSample.attempts;
const dates = new Set(anchor.sources.map((source) => source.day));
const anchorDate = [...dates].map((day) =>
  new Date(day).toLocaleDateString("en-US", { dateStyle: "long", timeZone: "UTC" })).join(" and ");
const anchorNote = anchorSample.complete
  ? `Anchor Browser ran separately on ${anchorDate} using the same ${TASKS} tasks.`
  : `Anchor Browser ran separately on ${anchorDate}. It passed ${anchor.first.passed} of ${anchorAttempts} attempts. ` +
    `${misses(anchor.first.misses)}. ${TASKS - anchorAttempts} tasks never started before the billing interruption.`;
if (oyaScript.rounds !== script.rounds || oyaScript.providers.oya.passed !== script.rounds || oyaScript.errors.length) {
  throw new Error("The Oya same-script rerun must pass the same number of rounds as the original study.");
}
const providers: Record<string, ScriptHost> = { ...script.providers, oya: oyaScript.providers.oya };
const scriptNote = dated(SCRIPT_RERUN, evidenceDay(RUNS.script[0]), `, ${script.rounds} rounds of the same script`);

/** A cell with no number: it never draws a bar and always sorts last. */
const words = (text: string): Cell => ({ value: null, text });
const measured = (value: number | null | undefined, text: string): Cell => (value == null ? words(text) : { value, text });

/** A pass count out of every task given. Zero is a measured zero, so it keeps its number. */
const passed = (n: number): Cell => ({ value: n, text: `${n}/${TASKS}` });

const sample = (runs: number) => runs === 1 ? "1 run" : `${runs} runs`;

/**
 * A median with the number of runs behind it. It is words, not a number to chart or sort: each host's
 * median covers only the tasks that host passed, so two hosts' medians are not over the same tasks.
 */
const over = (text: string, runs: number, none: string) => words(runs ? `${text} (${sample(runs)})` : none);

const NATIVE_METRICS: Metric[] = [
  { key: "saves", label: "Saves as", unit: "", direction: "none", chart: false, define: "What the vendor keeps from the first run to replay it." },
  { key: "firstPassed", label: "First run passed", unit: "tasks", direction: "higher", chart: true, max: TASKS,
    define: `Tasks of ${TASKS} where the official grader accepted the first run's answer.` },
  { key: "firstMisses", label: "First run misses", unit: "", direction: "none", chart: false,
    define: "Why the other first runs did not pass, as the runner or grader recorded it." },
  { key: "firstTime", label: "Median time, passed first runs", unit: "", direction: "none", chart: false,
    define: "Median from task start to final answer for successful runs. Includes shared answer extraction and excludes grading. Each host's median covers different tasks." },
  { key: "firstTokens", label: "Median tokens, passed first runs", unit: "", direction: "none", chart: false,
    define: "Median of each vendor's own reported count, input + output, over the runs that passed, without the shared answer extraction." },
  { key: "replayPassed", label: "N+1 replay pass rate", unit: "%", direction: "higher", chart: true, max: FULL_RATE,
    define: "Of each host’s first-run passes, how many passed again in a fresh session with verified zero model calls during navigation? Gemini reads the answer afterward." },
  { key: "replayMisses", label: "Replay misses", unit: "", direction: "none", chart: false,
    define: "First-run passes that did not pass again without a navigation model call. Failed first runs are excluded." },
  { key: "replayTime", label: "Median time, passed replays", unit: "", direction: "none", chart: false,
    define: "Median over the replays that passed, including the shared answer extraction. Each host's median covers different tasks." },
  { key: "replayCalls", label: "Navigation model calls, passed replays", unit: "", direction: "none", chart: false,
    define: "Each counted replay must have a measured zero. The separate Gemini answer reader is excluded." },
];

const NO_FIRST = "No first run passed";
const NO_REPLAY = "No replay passed";

/** A provider can have a graded first run without a verifiable replay. Only its replay cells stay unranked. */
function replayCells(eligible: number, replay: NativeHost["replay"]) {
  const rate = replayRate(eligible, replay, TASKS);
  if (replay?.passed == null || rate.value === null) {
    const missing = words(eligible && replay?.passed == null ? "No paired replays" : rate.text);
    return { replayPassed: rate, replayMisses: missing, replayTime: missing, replayCalls: missing };
  }
  const calls = replay.model_calls == null ? count(null) : `${count(replay.model_calls)} in ${sample(replay.passed)}`;
  return {
    replayPassed: rate, replayMisses: words(count(eligible - replay.passed)),
    replayTime: over(seconds(replay.completion_ms), replay.passed, NO_REPLAY),
    replayCalls: words(replay.passed ? calls : NO_REPLAY),
  };
}

/** A host's native values, or one "Not offered" for all of them with the reason. */
function nativeRow(slug: string): HostRow {
  const name = NAMES[slug];
  const { mechanism, first, replay } = hosts[slug];
  if (!mechanism) {
    const none = words("Not offered");
    return { slug, name, status: "Not offered", note: `${NOT_OFFERED[slug] ?? ""} Vendor docs read ${DOCS_READ}.`,
      cells: Object.fromEntries(NATIVE_METRICS.map((m) => [m.key, none])) };
  }
  return { slug, name, cells: {
    saves: words(mechanism.charAt(0).toUpperCase() + mechanism.slice(1)),
    firstPassed: slug === "anchor" && anchorAttempts < TASKS
      ? words(`${first.passed}/${anchorAttempts} · Unranked`) : passed(first.passed),
    firstMisses: words(misses(first.misses)),
    firstTime: over(seconds(first.completion_ms), first.passed, NO_FIRST),
    firstTokens: over(tokens(first.input, first.output), first.passed, NO_FIRST),
    ...replayCells(first.passed, replay),
  } };
}

/** Said in every same-script definition whose number is a median, so no timing reads as a single run. */
const MEDIAN = `Median of ${script.shared_rounds} rounds passed by every host.`;

const SCRIPT_METRICS: Metric[] = [
  { key: "passed", label: "Passed", unit: "", direction: "none", chart: false, define: "Attempts the official grader accepted." },
  { key: "handover", label: "Handed over", unit: "ms", direction: "lower", chart: true,
    define: `From the SDK's create request until Playwright is connected over CDP. Oya's includes one extra request that creates the no-proxy identity. ${MEDIAN}` },
  { key: "firstPage", label: "First page", unit: "ms", direction: "lower", chart: true,
    define: `From that connection until the signed-in dashboard has loaded, including the same 0.5 s pause on every host. ${MEDIAN}` },
  { key: "script", label: "Script", unit: "ms", direction: "lower", chart: true,
    define: `The checked-in steps, each waiting for the next element. No fixed pauses. ${MEDIAN}` },
  { key: "roundTrip", label: "Round trip", unit: "ms", direction: "lower", chart: true,
    define: `Each round measures 20 no-op calls and takes the median. Network distance affects this value. ${MEDIAN}` },
  { key: "cost", label: "Cost per run", unit: "USD", direction: "lower", chart: true,
    define: `One run at public list rates dated ${RATES_DATED}. Partial estimates exclude separately billed bandwidth. ${MEDIAN}` },
  { key: "billed", label: "Billed", unit: "seconds", direction: "lower", chart: true,
    define: `Time each host bills for one run. Billing minimums can make it longer than the session. ${MEDIAN}` },
];

/** A host's same-script values. */
function scriptRow(slug: string, p: ScriptHost): HostRow {
  return { slug, name: NAMES[slug], cells: {
    passed: words(`${p.passed}/${p.attempts}`),
    handover: measured(p.handover_ms, millis(p.handover_ms)), firstPage: measured(p.ready_ms, millis(p.ready_ms)),
    script: measured(p.script_ms, millis(p.script_ms)), roundTrip: measured(p.roundtrip_ms, millis(p.roundtrip_ms)),
    cost: { ...measured(p.usd, usd(p.usd, p.partial)), partial: p.partial },
    billed: measured(p.bill_ms, seconds(p.bill_ms)),
  } };
}

/** Each interrupted schedule retains its own denominator and never contributes to the charts. */
function interruption(source: string, report: { providers: Record<string, ScriptHost>; rounds: number; shared_rounds: number }, reason: string) {
  const data: Record<string, ScriptHost> = report.providers;
  const rows = alphabetical(Object.keys(data)).map((slug) => scriptRow(slug, data[slug]));
  const attempts = Object.values(data).reduce((sum, p) => sum + p.attempts, 0);
  return { source, day: evidenceDay(source), hosts: rows, shared: report.shared_rounds, attempts, scheduled: rows.length * report.rounds, reason };
}

const history = [
  interruption(RUNS.interrupted[0], interrupted, "Kernel’s dashboard menu did not become ready in round five. Round six never started."),
  interruption(RUNS.earlier[0], earlier, "The run stopped after round four. These medians were reconstructed from the recorded attempts."),
];

/** Original studies, hosts A–Z. Built on the server: only these display values reach the browser, never the raw evidence. */
export function studies(): Study[] {
  if (!completeScript(script)) throw new Error("The primary script snapshot requires a complete schedule and shared rounds.");
  const reports: Study[] = [
    { id: "native", group: "Agent browsers", status: "Measured", day: NATIVE_DAY,
      label: "Own agents and replay", title: "Own agents and replay",
      caveat: "Diagnostic · One round per task. Provider regions are unverified." +
        ` ${anchorNote}` +
        " Those runs used Perform Web Task without workflow capture. No saved workflows were available for N+1." +
        (native.discarded.length ? " Task 183 was rerun after an interruption." : "") +
        ` ${rerunNote}` +
        placementNote(OYA_RERUN.run, oyaRerun.native.oya.blocks + oyaRerun.native.oya.generated),
      runs: [...RUNS.native, OYA_RERUN.run],
      intro: `${TASKS} tasks, one round each, ${TIMEOUT_S} seconds per run. N+1 measures how often a first-run success repeats without an LLM navigating the browser. A model still reads the final answer. ${rerunNote}`,
      metrics: NATIVE_METRICS, hosts: alphabetical(Object.keys(hosts)).map(nativeRow), automation: anchorPilot },
    { id: "script", group: "Browser infrastructure", status: "Measured", day: evidenceDay(RUNS.script[0]),
      label: "Same script", title: "Same script",
      caveat: "Diagnostic · Provider regions are unverified. Browser builds and starting states differ or are missing. The charts use only the complete six-host run. Anchor’s estimate includes $0.01 per session." +
        ` ${scriptNote}` + placementNote(SCRIPT_RERUN, providers.oya.attempts), runs: [...RUNS.script, SCRIPT_RERUN],
      intro: `No model. One checked-in Playwright script, run ${ROUNDS} times from the same runner over CDP on every host. Timings use the ${script.shared_rounds} rounds every host passed. ${scriptNote}`,
      metrics: SCRIPT_METRICS, interrupted: history, hosts: alphabetical(Object.keys(providers)).map((slug) => scriptRow(slug, providers[slug])) },
  ];
  return reports.map(coverHosts);
}

/** Only Shared agent is published from the archived diagnostics. All report surfaces use this list. */
export function catalogue(): Entry[] {
  const [nativeReport, scriptReport] = studies();
  const sharedAgent = diagnostics().filter((study) => study.id === "baseline");
  return [nativeReport, ...sharedAgent, scriptReport, ...infrastructure()];
}
