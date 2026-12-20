// Check the deployment boundary before the release can attach a public hostname.
import { expect, test } from "bun:test";

const web = Bun.JSONC.parse(await Bun.file(new URL("./wrangler.jsonc", import.meta.url)).text());
const api = Bun.JSONC.parse(await Bun.file(new URL("../backend/wrangler.jsonc", import.meta.url)).text());

test("only the production website handles the apex and www hostnames", () => {
  expect(web.routes).toBeUndefined();
  expect(web.env.dev.routes).toBeUndefined();
  expect(web.env.prod.routes).toEqual([
    { pattern: "browserwars.ai/*", zone_name: "browserwars.ai" },
    { pattern: "www.browserwars.ai/*", zone_name: "browserwars.ai" },
  ]);
  expect(web.env.prod.workers_dev).toBe(false);
});

test("both websites bind to their own private API without exposing a public backend", () => {
  for (const name of ["dev", "prod"]) {
    const worker = { ...api, ...api.env[name] };
    expect(web.env[name].services).toEqual([{ binding: "API", service: worker.name }]);
    expect(worker.workers_dev).toBe(false);
    expect(worker.preview_urls).toBe(false);
    expect(worker.routes).toBeUndefined();
  }
});
