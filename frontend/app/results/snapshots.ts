// Only explicitly selected public summaries ship. Never discover run folders at request time.
import concurrent from "./concurrency.json";
import { concurrency } from "./concurrency";
import persistence from "./persistence.json";
import transfer from "./transfer.json";
import idle from "./idle.json";
import compatibility from "./compatibility.json";
import { measured, sameProtocol, type Evidence } from "./infrastructure";
import { evidenceDay } from "./evidence";
import { infraRerun, rerunNote } from "./rerun";
import { plans } from "./plans";
import type { Entry } from "./types";

/** Keep the evidence folder beside its unchanged snapshot for reproducible comparisons. */
export const snapshots: Record<string, [string, Evidence]> = {
  persistence: ["20261216T200746007798Z-infra", persistence],
  transfer: ["20261216T200550439634Z-infra", transfer],
  idle: ["20261216T201408213399Z-infra", idle],
  compatibility: ["20261216T200615562507Z-infra", compatibility],
};

/** Leave unrun studies visible even when their neighbours already have observations. */
export function infrastructure(): Entry[] {
  return plans.map((plan) => {
    const rerun = infraRerun(plan.id);
    if (plan.id === "concurrency") {
      const original = evidenceDay(Object.keys(concurrent)[0]);
      return concurrency(plan, concurrent, rerun && { run: rerun[0], evidence: rerun[1], note: rerunNote(rerun[0], original) });
    }
    const snapshot = snapshots[plan.id];
    if (!snapshot) return plan;
    const [run, evidence] = snapshot;
    if (!rerun || !sameProtocol(plan.id, rerun[1])) return measured(plan, run, evidence);
    // Oya's row is its own later observation. Every other row is the original one.
    const attempts = evidence.attempts.map((a) => (a.provider === "oya" ? rerun[1].attempts[0] : a));
    return measured(plan, run, { ...evidence, attempts }, { run: rerun[0], note: rerunNote(rerun[0], evidenceDay(run)) });
  });
}
