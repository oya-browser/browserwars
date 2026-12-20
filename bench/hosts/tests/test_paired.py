"""A failed answer, missing usage or mismatched fixture cannot establish a repeat advantage."""

import unittest

from constants import RATE_DATE
from costs import charge
from paired import expand
from study import summarize


class PairedTest(unittest.TestCase):
    """A single block has two possible follow-up orders and exactly one learning charge."""

    def setUp(self):
        jobs = expand([dict(task=344, provider="steel", round=1)], 3)
        self.plan = dict(study="reuse", schedule=jobs, region_status="unverified", providers=["steel"])
        self.rows = [
            dict(
                job,
                outcome="pass",
                fallback=False,
                browser_build="1",
                start_hash="a",
                model_version="gemini-3.6-flash",
                completion_ms=100,
                conversion_ms=25,
                artifact="saved" if job["arm"] == "first" else None,
                usage_complete=True,
                replay="completed" if job["arm"] == "optimized" else None,
                cleanup_failed=False,
                input=100,
                output=20,
                cloud_ms=1000,
            )
            for job in jobs
        ]
        for r in self.rows:
            r["usd"] = charge(r, RATE_DATE)
        self.opt = next(r for r in self.rows if r["arm"] == "optimized")
        self.opt["completion_ms"] = 50

    def result_for_host(self):
        """The provider summary is the public unit of comparison."""
        return summarize(self.plan, self.rows)["providers"]["steel"]

    def test_first_and_conversion_count_once(self):
        result = self.result_for_host()
        self.assertEqual(result["speedup"], 2)
        (pair,) = result["pairs"]
        self.assertEqual(pair["net_ms"], 25)
        self.assertEqual(pair["fresh_usd"]["hosting"], 2 * self.opt["usd"]["hosting"])

    def test_failures_exclude_speedup(self):
        for key, value in dict(
            outcome="fail",
            fallback=True,
            start_hash="b",
            replay="miss",
            usage_complete=False,
            cleanup_failed=True,
            browser_build="2",
        ).items():
            with self.subTest(key=key):
                old = self.opt[key]
                self.opt[key] = value
                self.assertIsNone(self.result_for_host()["speedup"])
                self.opt[key] = old

    def test_partial_total_suppresses_savings_only(self):
        self.opt["usd"]["total"] = None
        (pair,) = self.result_for_host()["pairs"]
        self.assertIsNone(pair["savings_usd"])
        self.assertEqual(pair["speedup"], 2)

    def test_unsupported_recording_remains_in_coverage(self):
        self.rows[0]["artifact"] = "no_actions"
        self.assertEqual(self.result_for_host()["blocks"], 1)
        self.assertEqual(self.result_for_host()["saved"], 0)
        self.assertIsNone(self.result_for_host()["speedup"])

    def test_oya_comparison_needs_confirmed_pacing(self):
        for row in self.rows:
            row["provider"] = "oya"
        self.plan["providers"] = ["oya"]
        self.assertEqual(summarize(self.plan, self.rows)["providers"]["oya"]["matched"], 0)
        self.opt["pacing"] = "performance"
        self.assertEqual(summarize(self.plan, self.rows)["providers"]["oya"]["matched"], 1)
