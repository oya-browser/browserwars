// Prove only the deployed canonical page can be submitted. All network traffic is simulated.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { runIndexNow } from "./indexnow.mjs";

const HOME = "https://browserwars.ai/";
const XML = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>${HOME}</loc></url>
</urlset>`;

function fixture({ sitemap = XML, proof, status = 200, failAt } = {}) {
  const calls = [];
  const fetchImpl = async (url, options) => {
    calls.push([url, options]);
    assert.equal(options.redirect, "error");
    assert.ok(options.signal instanceof AbortSignal);
    if (failAt === calls.length) throw new DOMException("Private transport message", "TimeoutError");
    if (url === HOME + "sitemap.xml") return new Response(sitemap);
    if (options.method === "POST") return new Response("Untrusted body", { status });
    assert.match(url, /^https:\/\/browserwars\.ai\/[a-z0-9-]{8,128}\.txt$/);
    const file = new URL("../frontend/public/" + url.slice(HOME.length), import.meta.url);
    return new Response(proof ?? readFileSync(file, "utf8"));
  };
  return { calls, fetchImpl };
}

for (const status of [200, 202]) {
  test(`HTTP ${status} is reported distinctly after one notification of the canonical page`, async () => {
    const { calls, fetchImpl } = fixture({ status });
    const result = await runIndexNow({ fetchImpl });
    assert.equal(result.status, status);
    assert.equal(calls.length, 3);
    const [endpoint, init] = calls[2];
    assert.equal(endpoint, "https://api.indexnow.org/indexnow");
    assert.equal(init.method, "POST");
    const payload = JSON.parse(init.body);
    assert.deepEqual(payload, {
      host: "browserwars.ai", key: calls[1][0].slice(HOME.length, -4),
      keyLocation: calls[1][0], urlList: [HOME],
    });
  });
}

test("dry run verifies the published sitemap and ownership file without posting", async () => {
  const { calls, fetchImpl } = fixture();
  const { status, payload } = await runIndexNow({ fetchImpl, dryRun: true });
  assert.equal(status, undefined);
  assert.equal(calls.length, 2);
  assert.deepEqual(payload.urlList, [HOME]);
});

test("empty, malformed, extra, foreign, noncanonical and fragment URLs stop at the sitemap", async () => {
  for (const sitemap of ["", "<html>blocked</html>", XML.slice(0, -10), XML.replace("</url>", "</url><url/>"),
    ...["https://elsewhere.invalid/", "https://www.browserwars.ai/", HOME + "#native"].map(url => XML.replace(HOME, url))]) {
    const { calls, fetchImpl } = fixture({ sitemap });
    await assert.rejects(runIndexNow({ fetchImpl }), /Unexpected sitemap/);
    assert.equal(calls.length, 1);
  }
});

test("an incorrect ownership file prevents notification", async () => {
  const { calls, fetchImpl } = fixture({ proof: "other" });
  await assert.rejects(runIndexNow({ fetchImpl }), /Incorrect IndexNow/);
  assert.equal(calls.length, 2);
});

test("an HTTP rejection or transport failure gives a safe retry diagnosis", async () => {
  await assert.rejects(runIndexNow(fixture({ status: 429 })), { message: "IndexNow returned HTTP 429" });
  await assert.rejects(runIndexNow({ fetchImpl: async () => new Response("private", { status: 503 }) }),
    { message: "Sitemap returned HTTP 503" });
  await assert.rejects(runIndexNow({ fetchImpl: async () => { throw new Error("Sitemap returned HTTP private"); } }),
    { message: "Sitemap request failed" });
});

test("each failed deadline halts the request chain without duplicate notifications", async () => {
  for (const failAt of [1, 2, 3]) {
    const { calls, fetchImpl } = fixture({ failAt });
    await assert.rejects(runIndexNow({ fetchImpl }), /timed out/);
    assert.equal(calls.length, failAt);
  }
});
