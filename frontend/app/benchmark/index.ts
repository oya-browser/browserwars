// Keep task performance separate from the synthetic input-size experiment.
import { tasks } from "./tasks";
export { tasks };
export { default as evidence } from "./evidence.json";

/** Each comparison changes either the host or the agent, so the other stays fixed. */
export const peers = ["Browser Use", "Browserbase", "Kernel", "Steel"] as const;
type Peer = typeof peers[number];
type Portal = keyof typeof tasks;
import { repetitions, maxSeed, order } from "./schedule";
export { repetitions, order } from "./schedule";
export * from "./catalog";
export * from "./protocol";
const milliseconds = 1000;
const digest = /^[a-f0-9]{64}$/;
const medianIndex = Math.floor(repetitions / 2);

/** A manually reviewed record of one fresh attempt, including failed tasks. */
export type Attempt = {
  trace: string;
  passed: boolean;
  input: number;
  output: number;
  wallMs: number;
  calls: number;
};

/** A single manifest fixes the conditions for both sides and the entire five-pair block. */
export type Block = {
  portal: Portal;
  peer: Peer;
  model: string;
  fixture: string;
  prompt: string;
  grader: string;
  startingState: string;
  maxCalls: number;
  timeoutMs: number;
  seed: number;
  versions: [string, string];
  date: string;
  pairs: { first: "oya" | "peer"; oya: Attempt; peer: Attempt }[];
};

// Populate only from reviewed trace summaries. Keep raw browser and model data private.
const published: Block[] = [];

function valid(run: Attempt, block: Block) {
  if (run.passed && run.wallMs > block.timeoutMs) return false;
  if (!Number.isSafeInteger(run.calls) || run.calls < 1 || run.calls > block.maxCalls) return false;
  const values = [run.input, run.output, run.wallMs];
  return digest.test(run.trace) && typeof run.passed === "boolean" && run.input > 0 && run.wallMs > 0 &&
    values.every(n => Number.isSafeInteger(n) && n >= 0);
}

function complete(block: Block) {
  const runs = block.pairs.flatMap(pair => [pair.oya, pair.peer]);
  const hashes = [block.fixture, block.prompt, block.grader];
  if (!Number.isInteger(block.seed) || block.seed < 1 || block.seed > maxSeed) return false;
  const schedule = order(block.seed);
  return block.pairs.length === repetitions && runs.every(run => valid(run, block)) &&
    block.pairs.every((pair, index) => pair.first === schedule[index]) &&
    new Set(runs.map(run => run.trace)).size === runs.length &&
    hashes.every(hash => digest.test(hash)) && block.model.startsWith("gemini-") &&
    [block.date, block.startingState, ...block.versions].every(value => value.trim()) &&
    [block.maxCalls, block.timeoutMs].every(n => Number.isSafeInteger(n) && n > 0);
}

/** Failures spend tokens too. No successes means no finite cost per success. */
function score(runs: Attempt[]) {
  const passed = runs.filter(run => run.passed).length;
  const input = runs.reduce((total, run) => total + run.input, 0);
  const output = runs.reduce((total, run) => total + run.output, 0);
  const times = runs.map(run => run.wallMs).sort((a, b) => a - b);
  return { passed, attempts: runs.length, input, output,
    perSuccess: passed ? Math.round((input + output) / passed) : null,
    seconds: times[medianIndex] / milliseconds };
}

/** Suppress incomplete blocks and keep host providers out of the agent column. */
export function compare(name: string, portal: string, blocks = published) {
  const peer = peers.find(item => item === name) ?? peers[0];
  const hostTest = peer !== "Browser Use";
  const block = blocks.find(item => item.peer === peer && item.portal === portal && complete(item));
  return {
    block, peer,
    sides: [
      { agent: "Oya", host: "Oya", stats: block && score(block.pairs.map(pair => pair.oya)) },
      { agent: hostTest ? "Oya" : peer, host: hostTest ? peer : "Oya",
        stats: block && score(block.pairs.map(pair => pair.peer)) },
    ],
  };
}
export { evaluate } from "./score";
export { readSheet, requiresValue, tail } from "./validate";
