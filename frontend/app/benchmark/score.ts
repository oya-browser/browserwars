// Only matched observations contribute to descriptive rankings. There is no overall score.
import { resolveStudy, type Selection, type Sheet } from "./protocol";
import { measurement, validate, type Observation } from "./validate";
import { repetitions } from "./schedule";

const million = 1_000_000;
const percent = 100;
const half = 2;

function median(values:number[]) {
  const sorted = [...values].sort((a,b) => a-b);
  const middle = Math.floor(sorted.length / half);
  return sorted.length % half ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / half;
}

// Every page in this controlled access cohort is known to be authorized.
function eventRate(runs:Observation[], label:string) {
  const events = new Map([
    ["Challenge rate",["challenge","captcha"]], ["CAPTCHA rate",["captcha"]],
    ["Denial rate",["denied"]], ["False positive rate",["challenge","captcha","denied"]],
  ]).get(label)!;
  return percent * runs.filter(run => events.includes(run.outcome)).length / repetitions;
}

function summary(runs:Observation[], matched:Observation[], selection:Selection) {
  const {metric} = resolveStudy(selection);
  const successes = runs.filter(run => run.outcome === "pass").length;
  const tokens = runs.reduce((sum,r) => sum + r.input + r.output,0);
  const cost = runs.reduce((sum,r) => sum + (r.costMicros ?? 0),0);
  const methods = {
    event: () => eventRate(runs,metric.label),
    rate: () => percent * successes / repetitions,
    median: () => matched.length ? median(matched.map(r => measurement(r,selection)!)) : null,
    tokens: () => successes ? tokens / successes : null,
    efficiency: () => tokens ? million * successes / tokens : null,
    cost: () => successes ? cost / successes / million : null,
  };
  return { successes, failures:runs.length-successes, tokens, score:methods[metric.rule]() };
}

/** A missing denominator suppresses both ranks. For medians show the jointly successful sample size. */
export function evaluate(sheet:Sheet, selected?:Selection) {
  const pairs = validate(sheet, selected);
  if (pairs.length < repetitions) return { completed:pairs.length, result:null };
  const both = pairs.filter(pair => pair.oya.outcome === "pass" && pair.peer.outcome === "pass");
  const side = (key:"oya"|"peer") => summary(pairs.map(p => p[key]), both.map(p => p[key]), sheet.selection);
  const oya = side("oya"), peer = side("peer");
  const {metric} = resolveStudy(sheet.selection);
  const delta = oya.score === null || peer.score === null ? null : oya.score-peer.score;
  const leader = delta === null ? null : delta === 0 ? "tie" : (delta > 0) === metric.higher ? "oya" : "peer";
  const differences = pairs.map(({oya:a,peer:b}) => ({
    success:Number(a.outcome === "pass") - Number(b.outcome === "pass"),
    wallMs:a.wallMs-b.wallMs, tokens:a.input+a.output-b.input-b.output,
    value:metric.rule === "median" && a.outcome === "pass" && b.outcome === "pass"
      ? measurement(a,sheet.selection)! - measurement(b,sheet.selection)! : null,
  }));
  return {completed:pairs.length, result:{ oya,peer,delta,leader,differences,joint:both.length }};
}
