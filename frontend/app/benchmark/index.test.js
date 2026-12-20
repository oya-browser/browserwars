// Pin matching, denominators and missing evidence at the public comparison boundary.
import { expect, test } from "bun:test";
import { compare, evidence, peers } from "./index";

const attempt = n => ({ trace: String(n).padStart(64,"0"), input: 100, output: 20, calls: 2, wallMs: n*1000, passed: n === 3 });
const block = {
  portal:"RadMD", peer:"Browser Use", model:"gemini-test", fixture:"a".repeat(64), prompt:"b".repeat(64),
  grader:"c".repeat(64), startingState:"fresh", maxCalls:30, timeoutMs:10000, seed:21,
  versions:["1","2"], date:"2026-12-12",
  pairs:[1,2,3,4,5].map(n => ({ first:n%2 ? "oya":"peer", oya:attempt(n), peer:attempt(n+5) })),
};

test("failed attempts contribute to tokens per success", () => {
  expect(compare(block.peer, block.portal, [block]).sides[0].stats)
    .toEqual({passed:1, attempts:5, input:500, output:100, perSuccess:600, seconds:3});
});
test("zero successes has no tokens per success", () => {
  expect(compare(block.peer, block.portal, [block]).sides[1].stats.perSuccess).toBeNull();
});
test("reject incomplete pairs", () => {
  expect(compare(block.peer, block.portal, [{...block, pairs:block.pairs.slice(1)}]).block).toBeUndefined();
});
test("reject duplicated traces", () => {
  expect(compare(block.peer, block.portal, [{...block, pairs:Array(5).fill(block.pairs[0])}]).block).toBeUndefined();
});
test("changing hosts preserves the agent and never borrows another host's results", () => {
  for (const name of peers.slice(1)) {
    const side = compare(name, block.portal, [block]).sides[1];
    expect(side).toEqual({agent:"Oya",host:name, stats:undefined});
  }
});
test("unknown selections fall back to the initial pair", () => {
  expect(compare("unknown","Carelon",[block]).peer).toBe("Browser Use");
});
test("bundled evidence is limited to safe fields", () => {
  for (const row of evidence.rows) {
    expect(Object.keys(row).sort()).toEqual(["after","before","fixture","portal"]);
    for (const input of [row.before,row.after]) {
      expect(Object.keys(input).sort()).toEqual(["chars","sha256","tokens"]);
      expect(input.sha256).toMatch(/^[a-f0-9]{64}$/);
    }
  }
});

test("a mismatched draw cannot qualify", () => {
  expect(compare(block.peer, block.portal, [{...block, seed:7}]).block).toBeUndefined();
});

test("an over-time success disqualifies the block", () => {
  expect(compare(block.peer, block.portal, [{...block, timeoutMs:2000}]).block).toBeUndefined();
});
test("timed-out failures still spend tokens", () => {
  const result = compare(block.peer, block.portal, [{...block, timeoutMs:3000}]);
  expect(result.sides[0].stats.perSuccess).toBe(600);
  expect(result.sides[1].stats.input).toBe(500);
});
test("exceeding the model call cap disqualifies the block", () => {
  expect(compare(block.peer, block.portal, [{...block, maxCalls:1}]).block).toBeUndefined();
});
