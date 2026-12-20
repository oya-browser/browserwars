// A replay is conditional on that host's own first-run success. Other studies cannot supply its score.
import type { Cell } from "./types";

/** A shared 100% scale keeps a perfect replay rate independent of the other hosts. */
export const FULL_RATE = 100;
const RATE_FORMAT = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });

/** A missing pass count means no replay cohort was measured. Zero is a measured result. */
export type Replay = { passed: number | null; model_calls: number | null; misses: Record<string, number> };
const validCount = (n: number) => Number.isSafeInteger(n) && n >= 0;

/** Older snapshots included a no-artifact placeholder for every first-run miss. Never credit those. */
function complete(eligible: number, passed: number, misses: Replay["misses"], tasks: number) {
  const counts = Object.values(misses);
  if (![eligible, passed, ...counts].every(validCount) || eligible > tasks || passed > eligible) return false;
  const recorded = counts.reduce((total, n) => total + n, passed);
  return recorded === eligible || (recorded === tasks && (misses.no_artifact ?? 0) >= tasks - eligible);
}

/** Compare exact rates. Only the displayed percentage is rounded. Missing call counts cannot certify a pass. */
export function replayRate(eligible: number, replay: Replay | null, tasks: number): Cell {
  if (replay?.passed == null) {
    const reason = eligible ? `No paired replays for ${eligible} ${eligible === 1 ? "pass" : "passes"}` : "No first-run passes";
    return { value: null, text: reason };
  }
  if (!complete(eligible, replay.passed, replay.misses, tasks)) throw new Error("Replay evidence does not match first-run passes.");
  if (!eligible) return { value: null, text: "No first-run passes" };
  if (replay.passed > 0 && replay.model_calls !== 0) {
    return { value: null, text: replay.model_calls == null ? "Model calls unverified" : "Model calls recorded" };
  }
  const fraction = replay.passed / eligible;
  return { value: fraction * FULL_RATE, text: `${replay.passed}/${eligible} (${RATE_FORMAT.format(fraction)})` };
}
