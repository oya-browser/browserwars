// Stagehand's own agent fills its local agent cache on the prepared page; a later session must hit that cache.
import { Stagehand } from "@browserbasehq/stagehand";
import { readFileSync } from "node:fs";

const data = JSON.parse(readFileSync(0, "utf8"));
if (!data.cdp.startsWith("wss://")) throw Error("Remote CDP required");
const stagehand = new Stagehand({
  env: "LOCAL", localBrowserLaunchOptions: { cdpUrl: data.cdp },
  cacheDir: data.dir, disableAPI: true, selfHeal: false, verbose: 0,
  model: { modelName: "google/" + data.model, apiKey: data.key },
});
let counted = { calls: 0, input: 0, output: 0, steps: 0 };
await stagehand.init();
try {
  const pages = stagehand.context.pages().filter(p => p.url() === data.url);
  if (pages.length !== 1) throw Error("Tab mismatch");
  // Only the fixed dashboard address enters the cache key. Magento's page URLs carry a per-session secret.
  const cache = stagehand.agentCache;
  const prepare = cache.prepareContext.bind(cache);
  cache.prepareContext = params => prepare({ ...params, page: { url: () => data.start } });
  const result = await stagehand.agent().execute({ instruction: data.task, page: pages[0] });
  const used = await stagehand.metrics;
  const hit = result.metadata?.cacheHit === true;
  counted = {
    // Stagehand reports tokens, not calls. A cache hit with no tokens made no model call.
    calls: hit && !used.totalPromptTokens ? 0 : 1,
    input: used.totalPromptTokens, output: used.totalCompletionTokens, steps: result.actions?.length ?? 0,
  };
  if (data.mode === "replay" && !hit) process.exitCode = 2;
  else if (!result.success) process.exitCode = 3;
} catch {
  process.exitCode = 1;
} finally {
  console.log(JSON.stringify(counted));
  await stagehand.close().catch(() => {});
}
