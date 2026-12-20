// Only explicitly selected public summaries ship. Never discover run folders at request time.
import concurrent from "./concurrency.json";
import { concurrency } from "./concurrency";
import persistence from "./persistence.json";
import transfer from "./transfer.json";
import idle from "./idle.json";
import compatibility from "./compatibility.json";
import { measured, type Evidence } from "./infrastructure";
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
    if (plan.id === "concurrency") return concurrency(plan, concurrent);
    const snapshot = snapshots[plan.id];
    return snapshot ? measured(plan, ...snapshot) : plan;
  });
}
