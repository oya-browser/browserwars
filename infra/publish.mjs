// GitHub Actions entry point for the protected production environment.
import { appendFileSync, readFileSync } from "node:fs";
import { setTimeout as sleep } from "node:timers/promises";
import { publish } from "./production.mjs";
import { workers } from "./workers.mjs";

const REQUEST_MS = 10_000;
const BACKOFF_MS = [0, 2_000, 4_000, 8_000, 16_000];
const REPOSITORY = "oya-browser/browserwars";
const { GITHUB_SHA, GITHUB_TOKEN, GITHUB_STEP_SUMMARY } = process.env;

function note(text) {
  console.log(text);
  appendFileSync(GITHUB_STEP_SUMMARY, text + "\n\n");
}

async function checkHead() {
  const response = await fetch(`https://api.github.com/repos/${REPOSITORY}/git/ref/heads/main`, {
    headers: { Authorization: `Bearer ${GITHUB_TOKEN}`, "User-Agent": "browserwars-release" },
    redirect: "error", signal: AbortSignal.timeout(REQUEST_MS),
  });
  if (!response.ok || (await response.json()).object?.sha !== GITHUB_SHA) {
    throw new Error("Could not confirm this commit is still the head of main");
  }
}

async function probe(domain, build) {
  for (const delay of BACKOFF_MS) {
    await sleep(delay);
    try {
      const result = await fetch(`https://${domain}/`, { redirect: "error", cache: "no-store", signal: AbortSignal.timeout(REQUEST_MS) });
      const page = result.ok && await result.text();
      if (page && page.includes(build) && page.includes('id="native"') && page.includes('id="method"')) {
        return note(`Verified https://${domain}/ for ${GITHUB_SHA}`);
      }
    } catch {
      // A transient edge error can clear while Cloudflare distributes the deployment.
    }
  }
  throw new Error(`New report not served at ${domain}`);
}

function validateEnvironment(env) {
  if (env.GITHUB_REPOSITORY !== REPOSITORY || env.GITHUB_REF !== "refs/heads/main" || env.GITHUB_EVENT_NAME !== "push" ||
      !/^[a-f0-9]{40}$/.test(GITHUB_SHA)) throw new Error("Production requires a push to main");
  if (!GITHUB_TOKEN || !GITHUB_STEP_SUMMARY || !env.CLOUDFLARE_ACCOUNT_ID || !env.CLOUDFLARE_API_TOKEN) {
    throw new Error("Check the GitHub production environment secrets");
  }
}

validateEnvironment(process.env);
const build = readFileSync(new URL("../frontend/.next/BUILD_ID", import.meta.url), "utf8").trim();
if (!build) throw new Error("Missing production build ID");
note(`## BrowserWars ${GITHUB_SHA}`);
await publish({ ...workers(GITHUB_SHA), checkHead, note, wait: sleep, probe: domain => probe(domain, build) });
