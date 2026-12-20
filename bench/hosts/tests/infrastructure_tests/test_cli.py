"""Nothing billable should happen on an offline command or invalid configuration."""

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import run
from infrastructure import STUDIES, collect
from infrastructure.store import Evidence


class Planning(unittest.TestCase):
    def test_plans_skip_settings_dataset_and_cloud(self):
        for study in STUDIES:
            with patch.object(sys, "argv", ["run.py", "--study", study]), patch("run.read_settings") as read, \
                    patch("run.tasks") as tasks, patch("infrastructure._live") as live, \
                    patch("sys.stdout", new_callable=io.StringIO) as output:
                self.assertEqual(run.main(), 0)
                result = json.loads(output.getvalue())
                self.assertEqual(result["mode"], "plan")
                self.assertIn("anchor", result["plan"]["providers"])
                self.assertEqual(result["plan"]["max_billable_sessions"],
                                 12 if study in ("persistence", "concurrency") else 6)
                for call in [read, tasks, live]:
                    call.assert_not_called()

    def test_invalid_schedule_or_plan_never_starts_a_session(self):
        for flags in ["idle --all", "transfer --rounds 2", "compatibility --tasks 41",
                      "concurrency --run", "idle --plan-label Test", "concurrency --providers steel --plan-label /bad",
                      "persistence --providers steel steel", "concurrency --plan-label Launch --run"]:
            with patch.object(sys, "argv", ["run.py", "--study", *flags.split()]), patch("sys.stderr"), \
                    patch("run.read_settings") as read, self.assertRaises(SystemExit):
                run.main()
            read.assert_not_called()

    def test_live_refuses_missing_keys_or_borrowed_oya(self):
        for env in [{}, {"OYA_API_KEY": "synthetic", "OYA_ORIGIN": "http://localhost"}]:
            with patch.object(sys, "argv", ["run.py", "--study", "idle", "--providers", "oya", "--run"]), \
                    patch("sys.stderr"), patch("run.read_settings", return_value=env), patch("infrastructure._live") as live:
                with self.assertRaises(SystemExit):
                    run.main()
                live.assert_not_called()


class Recording(unittest.IsolatedAsyncioTestCase):
    async def test_uncertain_release_stops_before_another_host(self):
        with tempfile.TemporaryDirectory() as root:
            store = Evidence(Path(root))
            manifest = dict(study="idle", providers=["oya", "anchor"])
            measure = AsyncMock(return_value=dict(provider="oya", cleanup_failed=True))
            result = await collect(manifest, {}, store, None, measure)
            self.assertFalse(result["complete"])
            measure.assert_awaited_once()
            self.assertFalse((store.directory / "summary.json").exists())
            self.assertTrue(json.loads((store.directory / "progress.json").read_text())["attempts"][0]["cleanup_failed"])

    async def test_interruption_identifies_pending_host_without_final_summary(self):
        with tempfile.TemporaryDirectory() as root:
            store = Evidence(Path(root))
            with self.assertRaises(TimeoutError):
                await collect(dict(study="transfer", providers=["steel"]), {}, store, None,
                              AsyncMock(side_effect=TimeoutError()))
            self.assertEqual(json.loads((store.directory / "progress.json").read_text())["pending"], "steel")
            self.assertFalse((store.directory / "summary.json").exists())

    async def test_completed_schedule_writes_summary_with_public_plan(self):
        with tempfile.TemporaryDirectory() as root:
            store = Evidence(Path(root))
            manifest = dict(study="concurrency", providers=["steel"], plan_label="Launch")
            result = await collect(manifest, {}, store, None, AsyncMock(return_value=dict(cleanup_failed=False)))
            self.assertEqual(json.loads((store.directory / "summary.json").read_text()), result)
            self.assertEqual(result["plan"]["plan_label"], "Launch")
