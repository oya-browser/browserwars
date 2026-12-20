// Bind dates, model attribution and worker totals to the evidence behind each study.
import placements from "./placements.json";
import { NAMES } from "./hosts";

type Placement = { warm: number; daytona: number; unverified: number; release?: string };
const SCRIPT_TASK = 344;
const SCRIPT_ROUNDS = 6;
type Miss = { provider: string; round: number; task: number; cleanup_failed: boolean; outcome: string };
type ScriptSummary = {
  rounds: number; shared_rounds: number; errors: Miss[];
  providers: Record<string, { attempts: number; passed: number }>;
};

type NativeSample = { tasks: number[]; rounds: number; timeout_s: number };
type AnchorSample = NativeSample & {
  reference: string; requested: string; extraction_model: string | null;
  sources: { run: string; day: string; tasks: number[]; interruption: { task: number; outcome: string } | null }[];
  agent_models: Record<string, number>; first: { passed: number; misses: Record<string, number> }; replay: null;
};

/** Plans record the request and passing attempts record the response version. Recheck both on refresh. */
export function verifiedAgentModel({ native, baseline, rerun }: { native: string[]; baseline: string[]; rerun: string[] }) {
  if (native.length !== 1 || native[0] !== "20261216T230610083662Z" ||
      baseline.length !== 1 || baseline[0] !== "20261216T205846989134Z" ||
      rerun.length !== 1 || rerun[0] !== "20261220T103642044766Z") return null;
  return { requested: "gemini-3.5-flash", reported: "gemini-3.6-flash" };
}

/** Keep the UTC day of collection stable across time zones and later report refreshes. */
export function evidenceDay(source: string): string {
  const date = /^(\d{4})(\d{2})(\d{2})T\d+Z(?:-infra)?$/.exec(source);
  if (!date) throw new Error("Invalid benchmark evidence ID.");
  const [, year, month, day] = date;
  const iso = `${year}-${month}-${day}`;
  if (!new Date(iso).toISOString().startsWith(iso)) throw new Error("Invalid benchmark evidence date.");
  return iso;
}

/** Each contributing source identifies its own tasks. A rejected startup contributes no score. */
function anchorSources({ reference, sources, tasks }: AnchorSample) {
  const seen = new Set([reference]);
  const attempted = sources.flatMap((s) => s.tasks);
  if (new Set(tasks).size !== tasks.length || attempted.some((id, i) => id !== tasks[i])) return 0;
  for (const { run, day, interruption } of sources) {
    if (seen.has(run) || evidenceDay(run) !== day || (interruption && !tasks.includes(interruption.task))) return 0;
    seen.add(run);
  }
  return attempted.length;
}

/** Verify each reported model independently. Requests cancelled at timeout can lack navigation metadata. */
function agentCounts(sample: AnchorSample, attempts: number, model: NonNullable<ReturnType<typeof verifiedAgentModel>>) {
  const { passed, misses } = sample.first;
  const counts = [passed, ...Object.values(misses)];
  if (!counts.every((n) => Number.isSafeInteger(n) && n >= 0) || counts.reduce((a, n) => a + n, 0) !== attempts) return false;
  const agents = Object.entries(sample.agent_models);
  const responses = agents.reduce((total, [, n]) => total + n, 0);
  return (passed === 0 || sample.extraction_model === model.reported) && responses > 0 && responses <= attempts &&
    responses >= attempts - (misses.timeout ?? 0) &&
    agents.every(([id, n]) => (id === model.requested || id === model.reported) && Number.isSafeInteger(n) && n > 0);
}

/** Never rank a shorter run or a supplement from a different primary study. */
export function completeAnchor(sample: AnchorSample, primary: NativeSample & { runs: string[] },
  model: ReturnType<typeof verifiedAgentModel>) {
  if (!model || sample.requested !== model.requested || sample.replay !== null) return null;
  if (primary.runs.length !== 1 || sample.reference !== primary.runs[0] ||
      primary.timeout_s !== sample.timeout_s || sample.rounds !== primary.rounds) return null;
  if (sample.tasks.length !== primary.tasks.length || sample.tasks.some((id, i) => id !== primary.tasks[i])) return null;
  const attempts = anchorSources(sample);
  if (!attempts || !agentCounts(sample, attempts, model)) return null;
  return { attempts, complete: attempts === primary.tasks.length };
}

/** An unobserved worker may have used either runtime. Never label it as a fallback. */
export function placementNote(source: string, starts: number, records: Record<string, Placement> = placements): string {
  const record = records[source];
  if (!record || !starts) return "";
  const { warm, daytona, unverified, release } = record;
  const counts = [warm, daytona, unverified];
  if (counts.some((n) => !Number.isSafeInteger(n) || n < 0) || warm + daytona + unverified !== starts) return "";
  const version = warm === starts && release && /^v\d+\.\d+\.\d+$/.test(release) ? ` ${release}` : "";
  return ` Oya${version} starts · ${warm} warm · ${daytona} Daytona · ${unverified} unverified.`;
}

/** Duplicate failures and interrupted schedules cannot supply the denominator for a ranked comparison. */
export function completeScript({ providers, rounds, shared_rounds, errors }: ScriptSummary): boolean {
  const names = Object.keys(NAMES);
  if (rounds !== SCRIPT_ROUNDS || Object.keys(providers).length !== names.length || !Array.isArray(errors)) return false;
  const missed = new Set(errors.map((e) => e.round));
  if (shared_rounds <= 0 || shared_rounds !== rounds - missed.size) return false;
  if (new Set(errors.map((e) => `${e.provider}:${e.round}`)).size !== errors.length) return false;
  return errors.every((e) => e.cleanup_failed === false && e.outcome !== "pass" && e.task === SCRIPT_TASK &&
    Number.isInteger(e.round) && e.round > 0 && e.round <= rounds && names.includes(e.provider)) &&
    names.every((name) => providers[name]?.attempts === rounds &&
      providers[name].passed === rounds - errors.filter((e) => e.provider === name).length);
}
