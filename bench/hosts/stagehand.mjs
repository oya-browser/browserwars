// Seed Stagehand's pinned local cache with the graded Gemini actions. No managed inference or healing.
import { Stagehand } from "@browserbasehq/stagehand";
import { readFileSync } from "node:fs";

const data = JSON.parse(readFileSync(0, "utf8"));
const replay = Boolean(data.cdp);
if (replay && !data.cdp.startsWith("wss://")) throw Error("Remote CDP required");
const stagehand = new Stagehand({
  env: "LOCAL", localBrowserLaunchOptions: { cdpUrl: data.cdp },
  cacheDir: data.dir, disableAPI: true, selfHeal: false, verbose: 0,
  llmClient: { modelName: "external-gemini", createChatCompletion: async () => { throw Error("Cache miss"); } },
});
const cache = stagehand.actCache;
// Only the fixed dashboard origin/path enters cache keys. Magento's login URL contains a session secret.
const key = await cache.prepareContext(data.instruction, {url: () => data.start});
if (!replay) {
  await cache.store(key, {actions: data.artifact});
  const stored = await cache.storage.readJson(key.cacheKey + ".json");
  if (stored.value?.actions?.length !== data.count) throw Error("Cache unavailable");
} else {
  await stagehand.init();
  try {
    const pages = stagehand.context.pages().filter(p => p.url() === data.url);
    if (pages.length !== 1) throw Error("Tab mismatch");
    const result = await cache.tryReplay(key, pages[0], data.timeout);
    if (!result) process.exitCode = 2;
    else if (!result.success || result.actions.length !== data.count) process.exitCode = 3;
  } finally {
    await stagehand.close();
  }
}
