// Check the N+1 rule independently of the historical ordering of these providers.
import { expect, test } from "bun:test";
import { replayRate } from "./replay";
import { ranked, sortHosts } from "./sort";

const result = (passed, missed, model_calls = 0) => ({ passed, misses: { fail: missed }, model_calls });
const row = (slug, passed, eligible) => ({
  slug, cells: { rate: replayRate(eligible, result(passed, eligible - passed), 20) },
});

test("ranks and sorts use precise rates even when a higher raw count loses", () => {
  const hosts = [row("a", 8, 20), row("b", 2, 4), row("c", 1, 2)];
  expect(ranked("rate", "higher", hosts).map(({ host, rank }) => [host.slug, rank]))
    .toEqual([["b", 1], ["c", 1], ["a", 3]]);
  expect(sortHosts(hosts, { key: "rate", dir: "asc" })[0].slug).toBe("a");
  expect(row("d", 1, 11).cells.rate.value).toBe(1 / 11 * 100);
});

test("half-tenths round up for display without affecting the rate", () => {
  expect(row("a", 1, 16).cells.rate).toEqual({ value: 6.25, text: "1/16 (6.3%)" });
});

test("zero passes and missing or positive navigation calls cannot create a ranked success", () => {
  expect(replayRate(0, result(0, 0), 20).value).toBeNull();
  for (const calls of [false, null, 1, -1]) expect(replayRate(2, result(1, 1, calls), 20).value).toBeNull();
  expect(replayRate(2, result(0, 2, null), 20).value).toBe(0);
});

test("unmeasured cohorts stay unranked with either form of missing aggregate", () => {
  for (const sample of [null, { passed: null, misses: {}, model_calls: null }]) {
    expect(replayRate(0, sample, 20)).toEqual({ value: null, text: "No first-run passes" });
    expect(replayRate(1, sample, 20)).toEqual({ value: null, text: "No paired replays for 1 pass" });
    expect(replayRate(9, sample, 20)).toEqual({ value: null, text: "No paired replays for 9 passes" });
  }
});

test("historical skips and current paired evidence give the same rate without counting ineligible misses", () => {
  const current = result(6, 4);
  const archived = { ...current, misses: { ...current.misses, no_artifact: 10 } };
  expect(replayRate(10, archived, 20)).toEqual(replayRate(10, current, 20));
  for (const invalid of [result(6, 14), result(6, 3), result(11, 0), result(6, -1)]) {
    expect(() => replayRate(10, invalid, 20)).toThrow();
  }
});
