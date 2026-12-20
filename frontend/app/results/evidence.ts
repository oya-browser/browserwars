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

/** Plans record the request and passing attempts record the response version. Recheck both on refresh. */
export function verifiedAgentModel({ native, baseline }: { native: string[]; baseline: string[] }) {
  if (native.length !== 1 || native[0] !== "20261220T173040008729Z" ||
      baseline.length !== 1 || baseline[0] !== "20261220T221634808526Z") return null;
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
