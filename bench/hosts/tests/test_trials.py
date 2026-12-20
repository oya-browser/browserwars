"""Exercise the complete scheduler with fake allocations. All terminal states keep their denominator."""

import unittest
from unittest.mock import patch

from paired import expand
from trials import block


class BlockTest(unittest.IsolatedAsyncioTestCase):
    """Success on one host or arm never substitutes for absent evidence on another."""

    async def study(self, outcome):
        """Execute the public scheduler with only synthetic data."""
        jobs = expand([dict(task=344, provider="steel", round=1)], 3)

        async def attempt(job, *args):
            return dict(job, **outcome)

        plan = dict(prompts={"344": "digest"})
        return await block(jobs, attempt, None, None, {}, plan, "prompt", None)

    async def test_no_saved_actions_grades_fresh_only(self):
        rows, stop = await self.study(
            dict(outcome="pass", phase="grade", cleanup_failed=False, usage_complete=True)
        )
        self.assertFalse(stop)
        self.assertEqual([r["outcome"] for r in rows], ["pass", "pass", "no_artifact"])

    async def test_uncertain_cleanup_stops(self):
        rows, stop = await self.study(
            dict(outcome="pass", phase="grade", cleanup_failed=True, usage_complete=True)
        )
        self.assertTrue(stop)
        self.assertEqual(len(rows), 1)

    async def test_confirmed_released_startup_failure_skips_block(self):
        rows, stop = await self.study(
            dict(
                outcome="startup_error",
                phase="startup",
                browser_build="123",
                cleanup_failed=False,
                usage_complete=False,
            )
        )
        self.assertFalse(stop)
        self.assertEqual([r["outcome"] for r in rows], ["startup_error", "startup_failed", "startup_failed"])

    async def test_missing_integrations_do_not_open_sessions(self):
        with patch("trials.readiness", return_value="Unavailable"):
            rows, stop = await self.study({})
        self.assertFalse(stop)
        self.assertTrue(all(r["skipped"] for r in rows))

    async def test_interrupted_second_arm_leaves_first_spend_in_scratch(self):
        import asyncio
        import json
        import tempfile
        from pathlib import Path

        from constants import RATE_DATE
        from journal import Journal

        jobs = expand([dict(task=344, provider="steel", round=1)], 3)

        async def attempt(job, *args):
            if job["arm"] != "first":
                raise asyncio.CancelledError
            return dict(
                job,
                outcome="pass",
                phase="grade",
                cleanup_failed=False,
                usage_complete=True,
                model_version="gemini-3.6-flash",
                input=5,
                output=5,
                cloud_ms=3600,
            )

        with tempfile.TemporaryDirectory() as tmp:
            journal = Journal(Path(tmp), dict(day=RATE_DATE, plan_hash="test"))
            with self.assertRaises(asyncio.CancelledError):
                await block(jobs, attempt, None, None, {}, {}, "prompt", None, checkpoint=journal.checkpoint)
            data = json.loads(journal.pending.read_text())
            self.assertTrue(data["finalized"])
            self.assertGreater(data["attempts"][0]["usd"]["hosting"], 0)

    async def test_unconfirmed_artifact_cleanup_stops_new_blocks(self):
        async def mark_uncertain(artifact):
            artifact.row["cleanup_failed"] = True

        async def fake_save(artifact, capture, row, *args):
            artifact.row = row
            return "saved"

        with patch("trials._save", fake_save), patch("trials.Artifact.aclose", mark_uncertain):
            rows, stop = await self.study(
                dict(outcome="pass", phase="grade", cleanup_failed=False, usage_complete=True)
            )
            self.assertTrue(stop)
            self.assertTrue(rows[0]["cleanup_failed"])
