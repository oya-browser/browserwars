import { expect, test } from "bun:test";
import app from "./index";

// Bindings are passed in rather than mocked: `app.request` takes the env a Worker would get, so
// these tests exercise the same code path production does.
//
// Passing that third argument drops the typed-response overload, so `json()` widens here in a way
// it does not for the frontend — annotate the body rather than trusting the matcher to narrow it.
const env = { ENVIRONMENT: "test" };

test("health reports the environment it is running in", async () => {
  const res = await app.request("/health", {}, env);
  expect(res.status).toBe(200);
  const body = (await res.json()) as { ok: boolean; environment: string };
  expect(body).toEqual({ ok: true, environment: "test" });
});

test("hello answers with the environment attached", async () => {
  const res = await app.request("/api/hello", {}, env);
  expect(res.status).toBe(200);
  const body = (await res.json()) as { message: string; environment: string };
  expect(body.environment).toBe("test");
});

test("unknown routes are a 404, not a 500", async () => {
  const res = await app.request("/nope", {}, env);
  expect(res.status).toBe(404);
});
