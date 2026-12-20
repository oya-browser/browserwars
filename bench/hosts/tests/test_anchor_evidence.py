"""A new provider's public scores must match the earlier sample without leaking private attempts."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from anchor_evidence import supplement
from anchor_native import ROUTED
from constants import MODEL_DEFAULT, MS, NATIVE_SAMPLE_SIZE, SEED, TIMEOUT
from native import expand
from study import schedule
from workload import digest

CASES = {i: f"task {i}" for i in range(NATIVE_SAMPLE_SIZE)}
BASE = dict(study="native", fixture_mode="hosted", rounds=1, seed=SEED, timeout_s=TIMEOUT, model=MODEL_DEFAULT,
            prompts={str(i): digest(text) for i, text in CASES.items()}, dataset_hash="dataset", origin="private")


def attempt(job):
    """Synthesize both arms so even a missing skip row is detectable."""
    fields = dict(job, cleanup_failed=False, prompt_hash=BASE["prompts"][str(job["task"])])
    if job["arm"] == "replay":
        return dict(fields, skipped=True, outcome="not_measured")
    return dict(fields, outcome="pass", phase="grade", direct_dashboard=True, start_hash="private",
                agent_model=MODEL_DEFAULT, agent_status="success", calls=1, completion_ms=1000,
                model_version=ROUTED[MODEL_DEFAULT], answer_hash="private", response="private")


def evidence(folder, provider, day, change=None, ids=CASES, **settings):
    """Write an internally consistent log, allowing intentional protocol drift in individual tests."""
    folder.mkdir(exist_ok=True)
    jobs = expand(schedule([provider], ids, 1, SEED))
    plan = dict(BASE, schedule=jobs, providers=[provider], day=day)
    plan["mechanisms"] = {"anchor": "Perform Web Task"} if provider == "anchor" else {}
    plan["prompts"] = {str(t): BASE["prompts"][str(t)] for t in ids}
    plan.update(settings)
    plan["plan_hash"] = digest(plan)
    (folder / "plan.json").write_text(json.dumps(plan))
    rows = [dict(attempt(job), plan_hash=plan["plan_hash"]) for job in plan["schedule"]]
    if change:
        change(rows)
    lines = [json.dumps(dict(row, trace_hash=digest(row))) for row in rows]
    (folder / "attempts.jsonl").write_text("\n".join(lines))


def declined(rows, outcome, task):
    """A refused browser has no solve phase, start hash, model request, or session duration."""
    index = next(i for i, r in enumerate(rows) if r["task"] == task)
    del rows[index + 2:]
    row = rows[index]
    for key in ("agent_model", "agent_status", "start_hash", "model_version", "answer_hash", "direct_dashboard"):
        del row[key]
    row.update(phase="startup", calls=0, outcome=outcome, completion_ms=None)


class SupplementTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name) / "20261216T010000000000Z"
        self.run = Path(scratch.name) / "20261218T010000000000Z"
        evidence(self.base, "oya", "2026-12-16")
        fake = patch("anchor_evidence.tasks", return_value=(CASES, BASE["dataset_hash"]))
        fake.start()
        self.addCleanup(fake.stop)

    def export(self, change=None, **settings):
        """Use the offline exporter with no files outside the test's scratch folder."""
        evidence(self.run, "anchor", "2026-12-18", change, **settings)
        return supplement(self.base, self.run)

    def test_only_graded_passes_count_and_replay_is_absent(self):
        result = self.export(lambda rows: rows[0].update(outcome="fail", completion_ms=3000))
        self.assertEqual(result["first"]["passed"], NATIVE_SAMPLE_SIZE - 1)
        self.assertEqual(result["first"]["misses"], {"fail": 1})
        self.assertEqual(result["first"]["completion_ms"], 1000)
        self.assertIsNone(result["replay"])
        self.assertNotIn("private", json.dumps(result))

    def test_a_full_timeout_is_a_miss_without_guessing_the_cancelled_agents_model(self):
        def expire(rows):
            row = rows[0]
            row.update(outcome="timeout", phase="solve", completion_ms=TIMEOUT * MS)
            for field in ("agent_status", "agent_model", "model_version", "answer_hash"):
                del row[field]
        result = self.export(expire)
        self.assertEqual(result["first"]["misses"], {"timeout": 1})
        self.assertEqual(result["agent_models"], {MODEL_DEFAULT: NATIVE_SAMPLE_SIZE - 1})

    def test_protocol_drift_and_incomplete_logs_are_refused(self):
        for changes in (dict(origin="other"), dict(model="different"), dict(timeout_s=TIMEOUT - 1),
                        dict(dataset_hash="other"), dict(rounds=2)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.export(**changes)
        with self.assertRaises(ValueError):
            self.export(lambda rows: rows.pop())

    def test_a_wrong_page_prompt_or_model_cannot_be_ranked(self):
        for changes in (dict(direct_dashboard=False), dict(prompt_hash="other"), dict(agent_model="other"),
                        dict(model_version="other"), dict(answer_hash=None), dict(phase="startup"),
                        dict(outcome="setup_error"), dict(cleanup_failed=True), dict(skipped=True)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.export(lambda rows: rows[0].update(changes))

    def test_even_zero_replay_calls_would_be_fabricated(self):
        with self.assertRaisesRegex(ValueError, "Unexpected replay"):
            self.export(lambda rows: rows[1].update(replay_model_calls=0))

    def interrupted(self):
        """Build the dated prefix and the separate unsuccessful billing check."""
        self.rejected = self.run.with_name("20261218T020000000000Z")
        self.resumed = self.run.with_name("20261219T010000000000Z")
        self.remaining = list(CASES)[-4:]
        evidence(self.run, "anchor", "2026-12-18", lambda rows: declined(rows, "startup_error", self.remaining[0]))
        evidence(self.rejected, "anchor", "2026-12-18",
                 lambda rows: declined(rows, "anchor_start_http_402", self.remaining[1]), ids=self.remaining[1:])
        return self.base, self.run, self.rejected

    def test_an_interruption_does_not_count_as_an_attempt(self):
        result = supplement(*self.interrupted())
        self.assertEqual(result["first"]["passed"], NATIVE_SAMPLE_SIZE - len(self.remaining))
        self.assertEqual(result["first"]["misses"], {})
        self.assertEqual([s["interruption"]["outcome"] for s in result["sources"]],
                         ["startup_error", "anchor_start_http_402"])
        self.assertEqual(result["sources"][1]["tasks"], [])

    def test_resume_combines_distinct_tasks_without_dropping_a_miss(self):
        prefix = self.interrupted()
        evidence(self.resumed, "anchor", "2026-12-19", lambda rows: rows[0].update(outcome="fail"), ids=self.remaining)
        result = supplement(*prefix, self.resumed)
        self.assertEqual(result["first"]["passed"], NATIVE_SAMPLE_SIZE - 1)
        self.assertEqual(result["first"]["misses"], {"fail": 1})
        self.assertEqual(result["sources"][-1]["day"], "2026-12-19")
        self.assertEqual([i for s in result["sources"] for i in s["tasks"]], list(CASES))

    def test_resume_refuses_overlap_omission_cleanup_failure_or_protocol_drift(self):
        prefix = self.interrupted()
        for ids in ([0, *self.remaining], self.remaining[:-1], [*self.remaining, self.remaining[-1]]):
            evidence(self.resumed, "anchor", "2026-12-19", ids=ids)
            with self.assertRaises(ValueError):
                supplement(*prefix, self.resumed)
        for changes in (dict(change=lambda rows: rows[0].update(cleanup_failed=True)),
                        dict(mechanisms={"anchor": "different"}), dict(mechanisms={}),
                        dict(origin="different"), dict(change=lambda rows: rows.pop())):
            evidence(self.resumed, "anchor", "2026-12-19", ids=self.remaining, **changes)
            with self.assertRaises(ValueError):
                supplement(*prefix, self.resumed)

    def test_never_replace_a_timed_out_attempt_with_a_new_one(self):
        prefix = self.interrupted()

        def started(rows):
            declined(rows, "startup_error", self.remaining[0])
            rows[-2].update(completion_ms=TIMEOUT * MS)

        evidence(self.run, "anchor", "2026-12-18", started)
        with self.assertRaisesRegex(ValueError, "Browser already started"):
            supplement(*prefix)
