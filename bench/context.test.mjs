// Use fake token responses and synthetic pages so the gate never bills a model.
import { expect, test } from "bun:test";
import { counter, histories, pair } from "./context.mjs";

test("mutation cannot change the original", () => {
  const [before, after] = histories("form", messages => messages.pop());
  expect(JSON.parse(before)).toHaveLength(7);
  expect(JSON.parse(after)).toHaveLength(6);
});

test("unchanged inputs get both counts and identical hashes", async () => {
  const texts = [];
  const count = counter("gemini-test", "private", async (url, options) => {
    expect(url).not.toContain("private");
    expect(options.redirect).toBe("error");
    texts.push(JSON.parse(options.body).contents[0].parts[0].text);
    return Response.json({totalTokens: 45});
  });
  const row = await pair("Carelon", "mock", () => {}, count);
  expect(texts).toHaveLength(2);
  expect(texts[0]).toEqual(texts[1]);
  expect(row.before).toEqual(row.after);
  expect(row.before.tokens).toBe(45);
  expect(JSON.stringify(row)).not.toContain("private");
});

test("offline counts code points without network access", async () => {
  const result = await counter("gemini-test", "", () => { throw Error(); })("🎯");
  expect(result).toMatchObject({ chars: 1, tokens: "offline" });
});

test("quota stops the batch and keeps the successful measurement", async () => {
  let calls = 0;
  const count = counter("gemini-test", "private", async () =>
    ++calls === 1 ? Response.json({ totalTokens: 2 }) : new Response("private", { status: 429 }));
  expect((await count("first")).tokens).toBe(2);
  expect((await count("next")).tokens).toBe("quota");
  expect((await count("last")).tokens).toBe("quota");
  expect(calls).toBe(2);
});

test("invalid totals are withheld", async () => {
  const count = counter("gemini-test", "key", async () => Response.json({totalTokens: -1}));
  expect((await count("test")).tokens).toBe("invalid");
});

test("exceptions cannot expose credentials", async () => {
  const count = counter("gemini-test", "key", async () => { throw Error("private error"); });
  expect((await count("test")).tokens).toBe("network");
});
