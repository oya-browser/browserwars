// Convert the two sanitized Anchor trials to display text without ever adding a ranked observation.
import { evidenceDay } from "./evidence";
import { count, exactSeconds } from "./format";
import type { AutomationTrial } from "./types";

const TASK = 344;
const ROUTES = new Map([["session", "Existing session"], ["demonstration", "Recorded demonstration"]]);
const WORKFLOW = new Map([["generation_failed", "Failed"], ["ready", "Ready"],
  ["timeout", "Timed out"], ["fallback_unconfirmed", "Fallback unverified"]]);
const GRADE = new Map([["pass", "Passed"], ["fail", "Failed"], ["timeout", "Timed out"],
  ["extraction_failed", "Extraction failed"], ["replay_failed", "Run failed"]]);

type Stage = { elapsed_ms: number; outcome: string };
type Evidence = {
  day: string; run: string; route: string; task: number; first: Stage;
  generation: Stage & { planned_agents: number | null };
  replay: (Stage & { agent_steps: number | null; model_calls: number | null }) | null;
};

function measurement(n: number) {
  if (!Number.isSafeInteger(n) || n < 0) throw new Error("Invalid Anchor pilot measurement.");
  return n;
}

function timed(stage: Stage, statuses: Map<string, string>) {
  const status = statuses.get(stage.outcome);
  if (!status) throw new Error("Unknown Anchor pilot outcome.");
  return `${status} · ${exactSeconds(measurement(stage.elapsed_ms))}`;
}

function counter(n: number | null) {
  return n === null ? "Not reported" : count(measurement(n));
}

function trial({ day, run, route, task, first, generation, replay }: Evidence): AutomationTrial {
  const label = ROUTES.get(route);
  if (!label || task !== TASK || evidenceDay(run) !== day || first.outcome !== "pass" ||
      (generation.outcome === "ready") !== Boolean(replay)) throw new Error("Inconsistent Anchor pilot.");
  return {
    source: run, day, route: label, first: timed(first, GRADE), generation: timed(generation, WORKFLOW),
    replay: replay ? timed(replay, GRADE) : "Not attempted",
    usage: replay && { planned: counter(generation.planned_agents), steps: counter(replay.agent_steps), calls: counter(replay.model_calls) },
  };
}

/** Keep failed generation visible alongside the recorded route, even when only one produced a replay. */
export function automationPilot(data: Evidence[]) {
  const distinct = new Set(data.map((r) => r.run)).size;
  if (distinct !== ROUTES.size || data.length !== distinct || new Set(data.map((r) => r.route)).size !== distinct) {
    throw new Error("Expected one Anchor pilot per route.");
  }
  return { task: TASK, trials: data.map(trial) };
}
