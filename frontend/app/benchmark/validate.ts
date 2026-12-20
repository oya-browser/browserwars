// Strict structural checks prevent mixed trials and extra private fields reaching the report.
import { controls, maxBytes, plan, resolveStudy, type Selection, type Sheet } from "./protocol";
import { repetitions } from "./schedule";

const digest = /^[a-f0-9]{64}$/;
const identifier = /^[a-zA-Z0-9][a-zA-Z0-9_.+:/ -]{0,95}$/;
const outcomes = ["pass","fail","timeout","challenge","captcha","denied","error"];
const maxCount = 1_000_000_000_000;
const fields = ["calls","input","output","wallMs"] as const;

/** Only normalized measurements from checked JSON reach the scorer. */
export type Observation = Omit<Sheet["pairs"][number]["oya"],"outcome"|"calls"|"input"|"output"|"wallMs"|"costMicros"|"value"> & {
  outcome:string; calls:number; input:number; output:number; wallMs:number;
  costMicros:number|null; value:number|null;
};

/** Fail closed with short, fixed messages instead of echoing data from an imported file. */
function check(condition:unknown, message:string): asserts condition {
  if (!condition) throw Error(message);
}

function exact(value:unknown, expected:object) {
  check(!!value && typeof value === "object" && !Array.isArray(value) &&
    Object.keys(value).length === Object.keys(expected).length &&
    Object.keys(expected).every(key => Object.hasOwn(value,key)), "Unexpected or missing fields. Use a fresh v2 plan.");
}

function same(actual:object, expected:object, message:string) {
  exact(actual,expected);
  check(Object.entries(expected).every(([key,value]) => Reflect.get(actual,key) === value), message);
}

const count = (n:unknown): n is number => typeof n === "number" && Number.isSafeInteger(n) && n >= 0 && n <= maxCount;
const label = (s:unknown) => typeof s === "string" && identifier.test(s);
const hash = (s:unknown) => typeof s === "string" && digest.test(s);

function auditControls(sheet:Sheet) {
  const c = sheet.settings;
  const {fixed,model} = resolveStudy(sheet.selection);
  exact(c,controls(sheet.selection));
  check(c.fixed === fixed && c.engine === sheet.selection.engine && c.build === sheet.selection.build,
    "Counterpart or browser build differs from the selection.");
  check([c.build,c.fixedVersion,c.taskId,c.region,c.startingState,sheet.versions.oya,sheet.versions.peer].every(label),
    "Set versions, build, task ID, region and starting state.");
  check([c.fixtureHash,c.graderHash,c.settingsHash,c.pricingHash,c.promptHash].every(hash), "Missing SHA-256 control hash.");
  check(label(c.model) && (model ? /^gemini-[a-z0-9.-]+$/.test(c.model) && c.maxCalls > 0 :
    c.model === "none" && c.maxCalls === 0), "Invalid model or call limit.");
  check([c.maxCalls,c.timeoutMs,c.concurrency].every(count) && c.timeoutMs > 0 && c.concurrency > 0, "Invalid limits.");
  check(typeof sheet.date === "string" && /^\d{4}-\d\d-\d\d$/.test(sheet.date) &&
    new Date(sheet.date).toJSON()?.slice(0,10) === sheet.date, "Use a valid YYYY-MM-DD date.");
}

function auditUsage(run:Observation, sheet:Sheet) {
  const {model, metric} = resolveStudy(sheet.selection);
  check(fields.every(key => count(run[key])) && run.wallMs > 0, "Missing or invalid usage.");
  check(run.calls <= sheet.settings.maxCalls, "Model call budget exceeded.");
  check(model ? (run.calls > 0 && run.input > 0) || (run.outcome !== "pass" && run.calls + run.input + run.output === 0)
    : run.calls + run.input + run.output === 0, "Inconsistent model usage.");
  check(run.costMicros === null ? metric.rule !== "cost" : count(run.costMicros), "Missing or invalid cost.");
  check(run.outcome !== "pass" || run.wallMs <= sheet.settings.timeoutMs, "Success after timeout.");
  check(run.outcome !== "timeout" || run.wallMs >= sheet.settings.timeoutMs, "Timeout before the time limit.");
}

const builtIn = new Map<string,keyof Pick<Observation,"calls"|"input"|"output"|"wallMs">>([
  ["Completion time","wallMs"],["Latency","wallMs"],["Model calls","calls"],["Input tokens","input"],["Output tokens","output"],
]);
const tails = new Map([["P95 latency",95],["P99 latency",99]]);
const minSamples = 100;
const maxSamples = 500;
/** Percentiles require inner timing samples and use the nearest-rank rule. */
export function tail(s:Selection) { return tails.get(s.metric); }

/** Computed metrics cannot be overridden by a supplied numeric score. */
export function requiresValue(s:Selection) {
  const {metric} = resolveStudy(s);
  return metric.rule === "median" && !builtIn.has(metric.label) && !tail(s);
}

/** Derive data from the raw counters whenever possible. */
export function measurement(run:Observation, s:Selection) {
  const percentile = tail(s);
  if (percentile) {
    const timings = [...run.samples].sort((a,b)=>a-b);
    return timings[Math.ceil(timings.length * percentile / minSamples) - 1];
  }
  const field = builtIn.get(s.metric);
  return field ? run[field] : run.value;
}

function auditValue(run:Observation, s:Selection) {
  check(Array.isArray(run.samples),"Expected an array of timings.");
  if (tail(s) && run.outcome === "pass") {
    check(run.samples.length >= minSamples && run.samples.length <= maxSamples &&
      run.samples.every(v => Number.isFinite(v) && v > 0 && v <= maxCount), "Expected 100–500 positive latency samples in ms.");
  } else check(!run.samples.length,"Unexpected timing samples.");
  const v = run.value;
  if (!requiresValue(s) || run.outcome !== "pass") {
    check(v === null, "Leave value null for failures and calculated metrics.");
    return;
  }
  check(typeof v === "number" && Number.isFinite(v) && Math.abs(v) <= maxCount, "A numeric observation is required.");
  check(v >= 0 || ["Context growth","Context reduction"].includes(s.metric), "Unexpected negative observation.");
  if (resolveStudy(s).metric.unit === "%") check(v <= 100, "Percentage exceeds 100.");
}

function auditRow(run:Observation, sheet:Sheet, side:"oya"|"peer", seen:Set<string>) {
  same(run.observed,sheet.settings,"Observed controls differ from the plan.");
  check(run.version === sheet.versions[side],"Participant version mismatch.");
  check(hash(run.trace) && !seen.has(run.trace), "Missing or repeated trace hash.");
  seen.add(run.trace);
  if (resolveStudy(sheet.selection).metric.rule === "event")
    check(["pass","challenge","captcha","denied"].includes(run.outcome),"Incomplete access observation. No event rank.");
  check(outcomes.includes(run.outcome), "Unsupported outcome. Quota errors invalidate the study.");
  auditUsage(run,sheet);
  auditValue(run,sheet.selection);
}

function checkedPairs(sheet:Sheet, template:Sheet) {
  const seen = new Set<string>();
  let sampleCount = 0;
  const pairs: {oya:Observation;peer:Observation}[] = [];
  for (const [index,pair] of sheet.pairs.entries()) {
    const expected = template.pairs[index];
    exact(pair,expected);
    check(pair.first === expected.first, "Run order differs from the original draw.");
    for (const side of ["oya","peer"] as const) {
      const run = pair[side] as Observation;
      exact(run,expected[side]);
      exact(run.observed,sheet.settings);
      if (run.outcome === null) {
        check(run.trace === "", "Blank attempts must have an empty trace.");
      } else {
        auditRow(run,sheet,side,seen);
        if (run.samples.length) {
          sampleCount ||= run.samples.length;
          check(run.samples.length === sampleCount,"Unequal latency sample counts.");
        }
      }
    }
    if (pair.oya.outcome !== null && pair.peer.outcome !== null) pairs.push(pair as typeof pairs[number]);
  }
  return pairs;
}

/** Validate even partial blocks before reporting progress. Never rank a subset. */
export function validate(sheet:Sheet, selected?:Selection) {
  check(sheet?.protocol === "browserwars/2" && !!sheet.selection, "Expected a BrowserWars v2 plan.");
  const template = plan(sheet.selection,sheet.seed);
  exact(sheet,template);
  exact(sheet.selection,{board:0,fixture:0,metric:0,peer:0,engine:0,build:0});
  if (selected) same(sheet.selection,selected,"Choose the same board, workload, metric, peer and browser build as the file.");
  exact(sheet.versions,template.versions);
  check(Array.isArray(sheet.pairs) && sheet.pairs.length === repetitions,"Expected five scheduled pairs.");
  auditControls(sheet);
  return checkedPairs(sheet,template);
}

/** Enforce the same byte limit in both environments. */
export function readSheet(text:string):Sheet {
  check(new TextEncoder().encode(text).length <= maxBytes,"File exceeds 128 KiB.");
  try { return JSON.parse(text); } catch { throw Error("Invalid JSON. Select a completed run sheet."); }
}
