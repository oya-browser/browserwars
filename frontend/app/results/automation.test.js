// Reject mismatched evidence before a pilot can appear beside the native charts.
import { expect, test } from "bun:test";
import { automationPilot } from "./automation";
import data from "./anchor-automation.json";

const [session, demo] = data;

test("an unsuccessful conversion cannot hide a replay or disappear from the pilot", () => {
  for (const rows of [[demo], [demo, demo], [{ ...session, replay: demo.replay }, demo],
    [session, { ...demo, replay: null }], [session, { ...demo, day: "2026-12-01" }],
    [session, { ...demo, task: 345 }], [session, { ...demo, route: "session" }]]) {
    expect(() => automationPilot(rows)).toThrow();
  }
});

test("independent model-call measurements preserve a confirmed zero and reject negative numbers", () => {
  const result = (calls) => automationPilot([session, { ...demo, replay: { ...demo.replay, model_calls: calls } }]);
  expect(result(null).trials[1].usage.calls).toBe("Not reported");
  expect(result(0).trials[1].usage.calls).toBe("0");
  expect(() => result(-1)).toThrow();
});

test("standalone trials retain their own grades and cannot supply a comparison summary", () => {
  const evidence = automationPilot([demo, session]);
  expect(evidence).not.toHaveProperty("summary");
  expect(evidence.trials.map((t) => t.replay)).toEqual(["Passed · 15.676 s", "Not attempted"]);
});

test("failed diagnostic replays preserve the observed time and step count", () => {
  const replay = { ...demo.replay, outcome: "fail", agent_steps: 2 };
  const { trials } = automationPilot([session, { ...demo, replay }]);
  expect(trials[1].replay).toBe("Failed · 15.676 s");
  expect(trials[1].usage.steps).toBe("2");
});
