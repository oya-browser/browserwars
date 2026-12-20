// Versioned matched-pair protocol shared by the local CLI and offline browser report.
import { agents, boards, engines, metricsFor, tools } from "./catalog";
import { order, repetitions } from "./schedule";

/** A cohort changes exactly one participant. Selection fields prevent accidental cross-study scoring. */
export type Selection = { board:string; fixture:string; metric:string; peer:string; engine:string; build:string };
/** The proposed cohort must be resolved from the catalog, never silently substituted. */
export function resolveStudy(s: Selection) {
  const board = boards.find(b => b.name === s.board);
  if (!board || !board.cases.includes(s.fixture) || !board.peers.includes(s.peer) || !engines.includes(s.engine))
    throw Error("Unsupported board, fixture, peer or engine.");
  const metric = metricsFor(board, s.fixture).find(m => m.label === s.metric);
  if (!metric) throw Error("This metric does not apply to the selected fixture.");
  const agent = agents.includes(s.peer);
  const model = board.model && !(board.name === "Replay" && s.fixture === "Model-free replay");
  return { board, metric, model, fixed: tools.includes(s.peer) ? "Oya host and agent loop" : agent ? "Oya host" : model ? "Oya agent" : "Oya test script" };
}

const first = boards[0];
/** Start with the enterprise fixture already supported by Oya's local tests. */
export const initial: Selection = {board:first.name, fixture:"Availity", metric:first.metrics[0].label,
  peer:first.peers[0], engine:engines[0], build:""};

/** Draw both possible starting sides across five pairs without modulo bias. */
export function draw() {
  const possibilities = 2 ** repetitions - 2;
  const range = 256;
  let value;
  do { value = crypto.getRandomValues(new Uint8Array(1))[0]; }
  while (value >= range - range % possibilities);
  return value % possibilities + 1;
}

/** Every run records its observed controls independently for exact matching to this plan. */
export function controls(s: Selection) {
  const {model, fixed} = resolveStudy(s);
  return {
    engine:s.engine, build:s.build, fixed, fixedVersion:"", taskId:"", region:"", startingState:"",
    fixtureHash:"", promptHash:"", graderHash:"", settingsHash:"", pricingHash:"",
    model:model ? "gemini-3.5-flash" : "none", maxCalls:model ? 30 : 0, timeoutMs:120000, concurrency:1,
  };
}

/** Blank cells mean no measurement. A genuine zero is a recorded value. */
export function plan(s: Selection, seed = draw()) {
  const settings = controls(s);
  const blank = () => ({observed:{...settings}, samples:[] as number[], version:"", trace:"", outcome:null as string|null, wallMs:null as number|null,
    calls:null as number|null, input:null as number|null, output:null as number|null, costMicros:null as number|null, value:null as number|null});
  return {
    protocol:"browserwars/2", selection:s, settings, seed, date:"", versions:{oya:"", peer:""},
    pairs:order(seed).map(first => ({first, oya:blank(), peer:blank()})),
  };
}

/** Structure to validate before deriving any rank. */
export type Sheet = ReturnType<typeof plan>;
/** Keep a bounded working set even for a malformed local file. */
export const maxBytes = 128 * 1024;
