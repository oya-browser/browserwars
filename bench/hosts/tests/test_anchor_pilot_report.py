"""Refuse incomplete and mismatched pilot summaries, including invented zero-call attestations."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from anchor_native import ROUTED
from anchor_pilot import main, pilot_plan
from anchor_pilot_report import export
from constants import ANCHOR_DEMO_METHOD, ANCHOR_PILOT_TASK, ARENA_DIGEST, HOSTED_ORIGIN, MODEL_DEFAULT


class PilotReportTest(unittest.TestCase):
    def setUp(self):
        cases = {ANCHOR_PILOT_TASK: "read"}
        env = dict(WEBARENA_MODE="hosted", WEBARENA_URL=HOSTED_ORIGIN, WEBARENA_IMAGE=ARENA_DIGEST,
                   GEMINI_MODEL=MODEL_DEFAULT)
        self.plan = pilot_plan(env, cases, "dataset")
        self.enterContext(patch("anchor_pilot_report.tasks", return_value=(cases, "dataset")))
        grade = dict(outcome="pass", phase="grade", direct_dashboard=True, start_hash="private",
                     answer_hash="private", cleanup_failed=False, calls=1, model_version=ROUTED[MODEL_DEFAULT],
                     completion_ms=1234)
        self.first = dict(grade, agent_model=MODEL_DEFAULT, agent_status="success", conversion="ready",
                          conversion_ms=6789, planned_agents=0, version_pinned=True, fallback_disabled=True,
                          cleanup_task="deleted")
        self.replay = dict(grade, replay="completed", session_verified=True, replay_model_calls=None)
        self.enterContext(patch("anchor_pilot_report.read_anchor_run",
                                return_value=(self.plan, [self.first, self.replay])))

    def report(self):
        return export(Path("20261218T000000000000Z"))

    def command(self):
        """Drive the live CLI decision with synthetic returned rows, without any cloud calls."""
        out, err = io.StringIO(), io.StringIO()
        with (patch("sys.argv", ["anchor_pilot.py", "--run"]), patch.dict("os.environ", {}, clear=True),
              patch("anchor_pilot.read_settings", return_value={}), patch("anchor_pilot.pilot_plan", return_value=self.plan),
              patch("anchor_pilot.tasks", return_value=({ANCHOR_PILOT_TASK: "read"}, "dataset")),
              patch("anchor_pilot._collect", return_value=(self.first, self.replay)),
              redirect_stdout(out), redirect_stderr(err)):
            status = main()
        return status, out.getvalue(), err.getvalue()

    def test_cli_signals_invalid_measurements_without_printing_provider_errors(self):
        for row in (self.first, self.replay):
            for reason in ("anchor_start_http_402", "hosted_site_error", "anchor_session", "private-error"):
                with self.subTest(reason=reason), patch.dict(row, outcome=reason):
                    status, out, err = self.command()
                    self.assertEqual(status, 1)
                    self.assertEqual(out, "")
                    self.assertIn("No valid pilot measurement", err)
                    self.assertNotIn(reason, err)
        with patch.dict(self.first, conversion_error="unconfirmed_owner"):
            self.assertEqual(self.command()[0], 1)

    def test_cli_completes_valid_measurements_including_real_misses(self):
        self.assertEqual(self.command()[0], 0)
        with patch.dict(self.replay, outcome="fail"):
            self.assertEqual(self.command()[0], 0)
        self.replay = dict(cleanup_failed=False, skipped=True, outcome="not_measured")
        with patch.dict(self.first, conversion_error="generation_failed"):
            self.assertEqual(self.command()[0], 0)
        self.first["outcome"] = "fail"
        for field in ("conversion", "cleanup_task", "conversion_ms", "planned_agents", "fallback_disabled", "version_pinned"):
            self.first.pop(field)
        self.assertEqual(self.command()[0], 0)

    def test_grader_acceptance_cannot_turn_missing_telemetry_into_zero(self):
        result = self.report()
        self.assertIsNone(result["replay"]["model_calls"])
        self.assertNotIn("private", str(result))
        self.assertNotIn("passed", result)

    def test_failed_generation_produces_no_replay(self):
        self.first.update(conversion_error="generation_failed")
        self.replay.clear()
        self.replay.update(cleanup_failed=False, skipped=True, outcome="not_measured")
        self.assertIsNone(self.report()["replay"])

    def test_recorded_route_requires_submission_and_keeps_steps_separate_from_model_calls(self):
        self.plan["mechanisms"]["anchor"] = ANCHOR_DEMO_METHOD
        with self.assertRaises(ValueError):
            self.report()
        self.first["demonstration"] = "submitted"
        self.replay["replay_agent_steps"] = 0
        result = self.report()
        self.assertEqual(result["route"], "demonstration")
        self.assertEqual(result["replay"]["agent_steps"], 0)
        self.assertIsNone(result["replay"]["model_calls"])
        with patch.dict(self.first, version_pinned=False), self.assertRaises(ValueError):
            self.report()

    def test_uncertain_cleanup_or_wrong_session_is_not_publishable(self):
        for field, value in (("cleanup_failed", True), ("session_verified", False),
                             ("replay_model_calls", -1), ("replay_model_calls", False)):
            with patch.dict(self.replay, {field: value}), self.assertRaises(ValueError):
                self.report()
        with patch.dict(self.first, cleanup_task="unknown"), self.assertRaises(ValueError):
            self.report()

    def test_protocol_or_fallback_changes_cannot_supply_a_grade(self):
        for key, value in (("timeout_s", 90), ("ai_fallback_enabled", True), ("study", "native")):
            with patch.dict(self.plan, {key: value}), self.assertRaises(ValueError):
                self.report()
        with patch.dict(self.first, fallback_disabled=False), self.assertRaises(ValueError):
            self.report()
