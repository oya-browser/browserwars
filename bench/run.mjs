// Run locally from the BrowserWars root. Next never loads the sibling checkout or Gemini key.
import { execFileSync } from "node:child_process";
import { readFile, rename, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { counter, pair } from "./context.mjs";

const root = resolve(process.env.OYA_SOURCE || "../oya-browser");
const source = "server/src/modules/agent";
const folder = "qa/portal-mocks/server/src/views/templates";
const forms = { Availity: "availity-request", Carelon: "carelon-new-order", RadMD: "radmd-request" };
const output = "frontend/app/benchmark/evidence.json";
const live = process.argv.includes("--gemini");
const model = process.env.GEMINI_MODEL || "gemini-3.5-flash";
const key = live ? process.env.GEMINI_API_KEY?.trim() : undefined;

function git(...args) {
  return execFileSync("git", ["-C", root, ...args], { encoding: "utf8" }).trim();
}

if (live && !key) throw Error("Set GEMINI_API_KEY in .env.local before running --gemini");
const revision = git("rev-parse", "HEAD");
const paths = [source + "/context.ts", source + "/constants.ts", folder];
if (git("status", "--porcelain", "--", ...paths)) throw Error("Commit or isolate the Oya fixture changes first");
const { trimContext } = await import(pathToFileURL(resolve(root, paths[0])).href);
const measure = counter(model, key);
const rows = [];
for (const [portal, name] of Object.entries(forms)) {
  const html = await readFile(resolve(root, folder, name + ".html"), "utf8");
  rows.push(await pair(portal, html, trimContext, measure));
}
const report = { revision, date: new Date().toISOString(), model: live ? model : null, rows };
const temp = output + "." + process.pid + ".tmp";
await writeFile(temp, JSON.stringify(report, null, 2) + "\n", { flag: "wx" });
await rename(temp, output);
console.table(rows.map(({ portal, before, after }) => ({
  portal, original: before.chars, trimmed: after.chars, tokensBefore: before.tokens, tokensAfter: after.tokens,
})));
if (live && rows.some(row => typeof row.after.tokens !== "number")) process.exitCode = 1;
