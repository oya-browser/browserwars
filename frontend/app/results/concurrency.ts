// Each account has a separate two-session run. Only readiness counts share a denominator.
import { millis } from "./format";
import { evidenceDay, placementNote } from "./evidence";
import { coverHosts, NAMES } from "./hosts";
import type { Evidence } from "./infrastructure";
import type { Cell, Entry, Metric, Plan } from "./types";

const SESSIONS = 2;
const metrics: Metric[] = [
  { key: "ready", label: "Sessions ready", unit: "sessions", direction: "higher", chart: true, max: SESSIONS,
    define: "How many of the two concurrent sessions became ready." },
  { key: "time", label: "Both ready", unit: "ms", direction: "none", chart: false,
    define: "Elapsed time until both sessions were ready. Only shown for two successes." },
  { key: "plan", label: "Plan", unit: "", direction: "none", chart: false,
    define: "Account tier at the time of the run. Undisclosed tiers cannot be compared." },
];

function valid({ plan, attempts, complete }: Evidence) {
  const [a] = attempts;
  if (!complete || plan.study !== "concurrency" || plan.protocol !== "browserwars-infra/1" ||
      plan.plan_label !== "Undisclosed" || JSON.stringify(plan.settings) !== JSON.stringify({ sessions: SESSIONS }) ||
      attempts.length !== 1 || plan.providers.length !== 1 || a.provider !== plan.providers[0] ||
      !Object.hasOwn(NAMES, a.provider) || a.cleanup_failed !== false) return false;
  if (a.outcome !== "measured") return ["timeout", "unavailable"].includes(a.outcome);
  const { ready, requested } = a.metrics ?? {};
  return requested === SESSIONS && typeof ready === "number" && Number.isInteger(ready) && ready >= 0 && ready <= SESSIONS;
}

function row({ attempts, plan }: Evidence) {
  const [a] = attempts;
  const ready = a.metrics?.ready;
  const ms = a.metrics?.all_ready_ms;
  const missing = a.outcome === "timeout" ? "Timed out" : "Unavailable";
  const value = a.outcome === "measured" && typeof ready === "number" ? ready : null;
  const time = value === SESSIONS && typeof ms === "number" && ms >= 0 ? millis(ms) : "Unmeasured";
  const words = (text: string): Cell => ({ text, value: null });
  return { slug: a.provider, name: NAMES[a.provider], cells: {
    ready: { value, text: value === null ? missing : `${value}/${SESSIONS}` },
    time: words(value === null ? missing : time), plan: words(plan.plan_label ?? "Undisclosed"),
  } };
}

/** Require exactly one independent run per known host on the same day before showing observations. */
export function concurrency(plan: Plan, sources: Record<string, Evidence>, rerun?: { run: string; note: string; evidence: Evidence }): Entry {
  const runs = Object.keys(sources);
  const data = Object.values(sources);
  const days = runs.map(evidenceDay);
  if (data.length !== Object.keys(NAMES).length || !data.every(valid) || new Set(days).size !== 1 ||
      new Set(data.map((e) => e.attempts[0].provider)).size !== data.length) return { ...plan, status: "Interrupted" };
  const oya = runs.find((run) => sources[run].plan.providers[0] === "oya");
  // A later single-host run replaces that host's row only when it is valid by the same rules as the original.
  const again = rerun && valid(rerun.evidence) && rerun.evidence.attempts[0].outcome === "measured" ? rerun : undefined;
  const note = again ? ` ${again.note}` : "";
  const hosts = data.map((e) => row(again && e.plan.providers[0] === again.evidence.plan.providers[0] ? again.evidence : e));
  return coverHosts({ ...plan, status: "Measured", runs: again ? [...runs, again.run] : runs, day: days[0], metrics, hosts,
    intro: `${plan.intro}${note}`,
    caveat: "Diagnostic · One two-session run per host. Account tiers are undisclosed." + note +
      (again ? placementNote(again.run, SESSIONS) : oya ? placementNote(oya, SESSIONS) : "") });
}
