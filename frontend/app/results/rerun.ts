// Oya's rows after it was run again by itself. Every other host keeps its original observation, and each study says so.
import script from "./script-oya-rerun.json";
import infra from "./infra-oya-reruns.json";
import { evidenceDay } from "./evidence";
import type { Evidence } from "./infrastructure";

/** The release production served during the rerun. */
export const OYA_RELEASE = "v1.0.398";
/** The evidence folder of Oya's same-script rerun, kept beside its unchanged summary. */
export const SCRIPT_RERUN = "20261220T135405480073Z";
export const oyaScript = script;
/** Oya's single-host rerun of each infrastructure study, by evidence folder. */
export const oyaInfra: Record<string, Evidence> = infra;

const longDate = (day: string) => new Date(day).toLocaleDateString("en-US", { dateStyle: "long", timeZone: "UTC" });

/** Readers must see that the two sides of a comparison were measured on different days. */
export function rerunNote(rerun: string, original: string, detail = "") {
  return `Oya was run again by itself on ${longDate(evidenceDay(rerun))} on ${OYA_RELEASE}${detail}. ` +
    `The other hosts’ results are from ${longDate(original)}.`;
}

/** Oya's rerun of one infrastructure study, or nothing when it was not run again. */
export function infraRerun(study: string): [string, Evidence] | undefined {
  return Object.entries(oyaInfra).find(([, e]) => e.plan.study === study);
}

/** Every rerun folder, so date checks and the dataset can tell Oya's later rows from the original study day. */
export const RERUN_IDS = [SCRIPT_RERUN, ...Object.keys(oyaInfra)];
