// Notify the shared IndexNow endpoint only after checking BrowserWars' live sitemap and public proof.
import { pathToFileURL } from "node:url";

const HOME = "https://browserwars.ai/";
const ENDPOINT = "https://api.indexnow.org/indexnow";
// IndexNow publishes this ownership marker at the root. It is not an API credential.
const KEY = "browserwars-ed7408338de124bb1633a194";
const PROOF = `${HOME}${KEY}.txt`;
const TIMEOUT_MS = 15_000;
const RECEIVED = 200;
const VALIDATING = 202;

/** Preserve only locally constructed status errors, never the remote response body. */
class StatusError extends Error {}

/** Accept exactly the single canonical entry that our Next sitemap generates, never arbitrary XML. */
function submission(xml) {
  const page = xml.trim().replace(/>\s+</g, "><");
  const declaration = '<?xml version="1.0" encoding="UTF-8"?>';
  const root = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">';
  if (page !== `${declaration}${root}<url><loc>${HOME}</loc></url></urlset>`) {
    throw new Error("Unexpected sitemap. Expected only the canonical BrowserWars homepage.");
  }
  return { host: new URL(HOME).host, key: KEY, keyLocation: PROOF, urlList: [HOME] };
}

async function discard(response) {
  await response.body?.cancel().catch(() => {});
}

/** Apply the deadline to the body too. Remote error text must never become Actions log commands. */
async function request(client, url, stage, init = {}) {
  const signal = AbortSignal.timeout(TIMEOUT_MS);
  try {
    const res = await client(url, { ...init, redirect: "error", signal });
    if (res.status === RECEIVED && !init.method) return await res.text();
    await discard(res);
    if (init.method && [RECEIVED, VALIDATING].includes(res.status)) return res.status;
    throw new StatusError(`${stage} returned HTTP ${res.status}`);
  } catch (error) {
    if (signal.aborted || error?.name === "TimeoutError") throw new Error(`${stage} timed out`);
    if (error instanceof StatusError) throw error;
    throw new Error(`${stage} request failed`);
  }
}

/** A dry run validates the deployed files using the same path without sending a notification. */
export async function runIndexNow({ dryRun = false, fetchImpl = fetch } = {}) {
  const payload = submission(await request(fetchImpl, `${HOME}sitemap.xml`, "Sitemap"));
  const proof = await request(fetchImpl, PROOF, "Ownership proof");
  if (proof.trim() !== KEY) throw new Error("Incorrect IndexNow ownership proof.");
  if (dryRun) return { payload };
  const status = await request(fetchImpl, ENDPOINT, "IndexNow", {
    method: "POST", body: JSON.stringify(payload),
    headers: { "Content-Type": "application/json; charset=utf-8" },
  });
  return { payload, status };
}

async function main(args) {
  if (args.length && args.join(" ") !== "--dry-run") throw new Error("Usage: node infra/indexnow.mjs [--dry-run]");
  const { payload, status } = await runIndexNow({ dryRun: args.length > 0 });
  if (!status) return console.log(`Validated sitemap and ownership for ${payload.urlList.join(", ")}. No notification sent.`);
  const note = status === VALIDATING ? "Pending key validation" : "Accepted for processing";
  console.log(`IndexNow HTTP ${status}. ${note}. Submitted ${payload.urlList.join(", ")}.`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main(process.argv.slice(2)).catch(error => {
    console.error(error.message);
    process.exitCode = 1;
  });
}
