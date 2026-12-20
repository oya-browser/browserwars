"""A split native run merges into one summary only when its folders agree and no task is counted twice."""

import json
import tempfile
import unittest
from pathlib import Path

from merge import merged
from workload import digest

HOSTS = ["oya", "steel"]


def rows_for(task, outcomes=("pass", "pass"), ms=(1000, 500)):
    """One finished block per host: Oya with the given outcomes, Steel skipped as not offered."""
    first, second = outcomes
    oya = [
        dict(task=task, round=1, provider="oya", arm="generate", outcome=first, completion_ms=ms[0],
             generate_input=100, generate_output=10, artifact="saved" if first == "pass" else "generation_failed"),
        dict(task=task, round=1, provider="oya", arm="replay", outcome=second, completion_ms=ms[1], phase="grade",
             replay="completed" if second == "pass" else "attempted", replay_model_calls=0),
    ]
    steel = [dict(task=task, round=1, provider="steel", arm=arm, outcome="not_offered", skipped=True)
             for arm in ("generate", "replay")]
    return oya + steel


def write(root, name, rows, seed=42, cut=None, providers=HOSTS):
    """A run folder whose plan and rows carry valid hashes. `cut` keeps only the first rows, as a kill would."""
    prompts = {str(r["task"]): f"prompt-{r['task']}" for r in rows}
    plan = dict(providers=providers, rounds=1, seed=seed, prompts=prompts, day="2026-12-14", timeout_s=120,
                schedule=[{k: r[k] for k in ("task", "round", "provider", "arm")} for r in rows])
    plan["plan_hash"] = digest(plan)
    folder = root / name
    folder.mkdir()
    (folder / "plan.json").write_text(json.dumps(plan))
    lines = [dict({"prompt_hash": prompts[str(r["task"])]}, **r, plan_hash=plan["plan_hash"]) for r in rows[:cut]]
    (folder / "attempts.jsonl").write_text("".join(json.dumps(dict(r, trace_hash=digest(r))) + "\n" for r in lines))
    return folder


class MergeTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def test_a_failed_setup_is_never_exported_as_a_measured_zero(self):
        rows = rows_for(1)
        rows.extend([dict(task=1, round=1, provider="anchor", arm="generate", outcome="setup_error"),
                     dict(task=1, round=1, provider="anchor", arm="replay", outcome="not_measured", skipped=True)])
        folder = write(self.root, "invalid", rows, providers=[*HOSTS, "anchor"])
        with self.assertRaisesRegex(ValueError, "invalid native"):
            merged([folder])

    def test_legacy_skipped_first_runs_are_never_promoted_to_scores(self):
        rows = [dict(task=1, round=1, provider="anchor", arm=a, outcome="not_measured", skipped=True)
                for a in ("generate", "replay")]
        folder = write(self.root, "archived", rows, providers=["anchor"])
        host = merged([folder])["native"]["anchor"]
        self.assertIsNone(host["first"]["passed"])
        self.assertIsNone(host["replay"]["passed"])

    def test_an_unfinished_task_is_dropped_whole_and_listed(self):
        a = write(self.root, "A", rows_for(1) + rows_for(2, ("pass", "fail")), cut=6)
        b = write(self.root, "B", rows_for(2))
        report = merged([a, b])
        self.assertEqual(report["tasks"], [1, 2])
        self.assertEqual(report["native"]["oya"]["replay"]["passed"], 2)
        self.assertIn("task 2 discarded from A: incomplete block", report["exclusions"])
        self.assertEqual([(d["arm"], d["outcome"]) for d in report["discarded"]], [("generate", "pass"), ("replay", "fail")])

    def test_an_interrupt_cannot_hide_unconfirmed_cleanup_in_the_discarded_task(self):
        rows = rows_for(1) + rows_for(2)
        rows[4]["cleanup_failed"] = True
        rows[5].update(outcome="cleanup_failed", skipped=True)
        partial = write(self.root, "partial", rows, cut=6)
        resumed = write(self.root, "resumed", rows_for(2))
        with self.assertRaisesRegex(ValueError, "cleanup"):
            merged([partial, resumed])

    def test_a_task_finished_in_two_runs_is_refused(self):
        a, b = write(self.root, "A", rows_for(1)), write(self.root, "B", rows_for(1))
        with self.assertRaisesRegex(ValueError, "two runs"):
            merged([a, b])

    def test_a_different_provider_or_round_cannot_replace_a_missing_pair_in_the_plan(self):
        rows = rows_for(1)
        cases = {"round": dict(round=2), "duplicate": dict(provider="oya"), "unknown": dict(provider="browserbase")}
        for name, change in cases.items():
            replaced = rows[:2] + [dict(row, **change) for row in rows[2:]]
            folder = write(self.root, name, replaced)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "schedule"):
                merged([folder])

    def test_runs_planned_differently_are_refused(self):
        a, b = write(self.root, "A", rows_for(1)), write(self.root, "B", rows_for(2), seed=7)
        with self.assertRaisesRegex(ValueError, "planned differently"):
            merged([a, b])

    def test_each_folder_supplies_its_own_planned_prompts(self):
        first = write(self.root, "A", rows_for(1))
        wrong = [dict(row, prompt_hash="prompt-1") for row in rows_for(2)]
        second = write(self.root, "B", wrong)
        with self.assertRaisesRegex(ValueError, "prompt"):
            merged([first, second])

    def test_a_changed_row_is_refused(self):
        a = write(self.root, "A", rows_for(1, ("fail", "no_artifact")))
        log = a / "attempts.jsonl"
        log.write_text(log.read_text().replace('"outcome": "fail"', '"outcome": "pass"'))
        with self.assertRaisesRegex(ValueError, "Trace mismatch"):
            merged([a])

    def test_a_changed_plan_is_refused(self):
        a = write(self.root, "A", rows_for(1))
        plan = a / "plan.json"
        plan.write_text(plan.read_text().replace('"seed": 42', '"seed": 43'))
        with self.assertRaisesRegex(ValueError, "Changed protocol"):
            merged([a])

    def test_rows_out_of_the_planned_order_are_refused(self):
        a = write(self.root, "A", rows_for(1))
        log = a / "attempts.jsonl"
        log.write_text("".join(reversed(log.read_text().splitlines(keepends=True))))
        with self.assertRaisesRegex(ValueError, "Unexpected attempt"):
            merged([a])

    def test_medians_cover_passed_runs_only(self):
        rows = rows_for(1, ms=(1000, 500)) + rows_for(2, ms=(3000, 700)) + rows_for(3, ("timeout", "no_artifact"), ms=(9000, None))
        oya = merged([write(self.root, "A", rows)])["native"]["oya"]
        self.assertEqual(oya["first"], dict(passed=2, misses={"timeout": 1}, completion_ms=2000, input=100, output=10))
        self.assertEqual(oya["replay"], dict(passed=2, misses={}, completion_ms=600, model_calls=0))

    def test_no_passed_run_leaves_the_median_unmeasured(self):
        oya = merged([write(self.root, "A", rows_for(1, ("fail", "no_artifact")))])["native"]["oya"]
        self.assertIsNone(oya["first"]["completion_ms"])
        self.assertIsNone(oya["replay"]["passed"])
        self.assertIsNone(oya["replay"]["model_calls"])

    def test_only_first_run_passes_are_in_the_replay_denominator(self):
        rows = rows_for(1) + rows_for(2, ("pass", "fail")) + rows_for(3, ("timeout", "no_artifact"))
        host = merged([write(self.root, "A", rows)])["native"]["oya"]
        self.assertEqual(host["blocks"], 3)
        self.assertEqual(host["eligible"], host["first"]["passed"])
        self.assertEqual(host["replay"]["passed"], 1)
        self.assertEqual(host["replay"]["misses"], {"fail": 1})

    def test_invalid_saves_grades_and_navigation_counters_never_supply_a_pass_or_timing(self):
        rows = rows_for(1)
        for task, change in enumerate([{"replay_model_calls": value} for value in (False, -1, None, 1, 0.0)]
                                      + [dict(replay="attempted"), dict(phase="solve"), dict(skipped=True)], start=2):
            block = rows_for(task, ms=(1000, 9000))
            block[1].update(change)
            rows.extend(block)
        missing = rows_for(10)
        missing[0]["artifact"] = "generation_failed"
        host = merged([write(self.root, "A", rows + missing)])["native"]["oya"]
        self.assertEqual((host["eligible"], host["replayed"], host["replay"]["passed"]), (10, 1, 1))
        self.assertEqual(host["replay"]["completion_ms"], 500)
        self.assertEqual(host["replay"]["model_calls"], 0)
        self.assertEqual(sum(host["replay"]["misses"].values()), 9)


if __name__ == "__main__":
    unittest.main()
