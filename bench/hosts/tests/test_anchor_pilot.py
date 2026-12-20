"""A fresh demonstration and replay share no browser state and never patch historical results."""

import asyncio
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import AsyncMock, patch

from agent import AbortStudy
from anchor_pilot import main, pair
from anchor_workflow import AnchorWorkflow
from constants import ANCHOR_PILOT_TASK, MODEL_DEFAULT
from journal import Journal
from merge import read_run
from native import expand
from providers import Endpoint
from tests.test_anchor_native import prepared
from workload import digest


class PilotCommandTest(unittest.TestCase):
    def test_debug_output_is_refused_before_secrets_or_provisioning(self):
        for env in ({"DEBUG": "pw:channel"}, {"DEBUG": "pw:*"}, {"DEBUG": "*"}, {"DEBUGP": ""}):
            out, err = io.StringIO(), io.StringIO()
            with (self.subTest(env=env), patch.dict("os.environ", env, clear=True),
                  patch("sys.argv", ["anchor_pilot.py", "--run", "--demonstration"]),
                  patch("anchor_pilot.read_settings", return_value={"ANCHORBROWSER_API_KEY": "private-test-value"}) as read,
                  patch("anchor_pilot._collect") as collect, redirect_stdout(out), redirect_stderr(err)):
                self.assertEqual(main(), 1)
                read.assert_not_called()
                collect.assert_not_called()
                self.assertEqual(out.getvalue(), "")
                self.assertIn("Unset DEBUG and DEBUGP", err.getvalue())
                self.assertNotIn("private-test-value", err.getvalue())

    def test_debug_environment_allows_offline_plan_without_provisioning(self):
        with (patch.dict("os.environ", {"DEBUGP": "1"}), patch("sys.argv", ["anchor_pilot.py"]),
              patch("anchor_pilot.read_settings") as read, redirect_stdout(io.StringIO()) as out):
            self.assertEqual(main(), 0)
            self.assertIn("Plan only", out.getvalue())
            read.assert_not_called()


class PilotTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        jobs = expand([dict(provider="anchor", round=1, task=ANCHOR_PILOT_TASK)])
        self.plan = dict(day="2026-12-18", schedule=jobs)
        self.plan["plan_hash"] = digest(self.plan)
        (self.directory / "plan.json").write_text(json.dumps(self.plan))
        self.log = Journal(self.directory, self.plan)
        self.flow = AnchorWorkflow(None)
        self.flow.generate = AsyncMock(side_effect=self.generate)
        self.flow.configure = AsyncMock(return_value=0)
        self.flow.remove = AsyncMock()
        self.flow.replay = AsyncMock()
        self.extract = AsyncMock(return_value={"answer": "never saved"})
        self.first_outcome = "pass"
        self.failed_cleanup = False
        self.sessions = []

    async def generate(self, prompt):
        """An owned workflow can be cleaned even after the provider starts a job that fails."""
        self.assertEqual(self.flow.first_session, "private-generate")
        self.assertNotIn("schema", prompt)
        self.flow.task_id = "private-workflow"

    async def attempt(self, job, drive, checkpoint):
        """Supply two independent synthetic endpoints and the same extraction policy."""
        session = "private-" + job["arm"]
        self.sessions.append(session)
        endpoint = Endpoint("wss://example.test", anchor_task=AsyncMock(return_value=(MODEL_DEFAULT, "success")),
                            anchor_session_id=session)
        row = dict(job, calls=1, usage_complete=False, cleanup_failed=self.failed_cleanup)
        await drive(prepared(), None, {}, MODEL_DEFAULT, "read. Final answer: schema", row, None, endpoint)
        return dict(row, outcome=self.first_outcome if job["arm"] == "generate" else "pass")

    async def execute(self):
        """Persist only the reduced result after provider cleanup."""
        with patch("anchor_pilot.extract", self.extract):
            return await pair(self.flow, self.plan, "read. Final answer: schema", self.log, self.attempt)

    async def test_each_arm_extracts_independently_and_no_identifiers_enter_evidence(self):
        rows = await self.execute()
        self.assertEqual(self.sessions, ["private-generate", "private-replay"])
        self.assertEqual(self.extract.await_count, 2)
        self.flow.replay.assert_awaited_once_with("private-replay", self.flow.replay.await_args.args[1])
        self.flow.remove.assert_awaited_once()
        self.assertEqual(rows[0]["cleanup_task"], "deleted")
        self.assertNotIn("private-", json.dumps(rows))
        self.assertNotIn("never saved", json.dumps(rows))
        self.assertEqual(read_run(self.directory)[1], rows)

    async def test_failed_grade_never_generates(self):
        self.first_outcome = "fail"
        first, second = await self.execute()
        self.flow.generate.assert_not_called()
        self.assertTrue(second["skipped"])
        self.assertNotIn("cleanup_task", first)

    async def test_uncertain_release_stops_before_conversion(self):
        self.failed_cleanup = True
        await self.execute()
        self.flow.generate.assert_not_called()
        self.assertEqual(len(self.sessions), 1)

    async def test_a_timeout_during_generation_never_opens_the_second_session(self):
        self.flow.generate.side_effect = TimeoutError()
        first, second = await self.execute()
        self.assertEqual(first["conversion_error"], "timeout")
        self.assertEqual(first["cleanup_task"], "unknown")
        self.assertTrue(second["skipped"])
        self.assertEqual(len(self.sessions), 1)

    async def test_failed_generation_removes_the_task_and_skips_replay(self):
        async def failed(instruction):
            await self.generate(instruction)
            raise AbortStudy("generation_failed")
        self.flow.generate.side_effect = failed
        first, second = await self.execute()
        self.assertEqual(first["conversion_error"], "generation_failed")
        self.flow.remove.assert_awaited_once()
        self.assertTrue(second["skipped"])

    async def test_uncertain_deletion_is_visible_and_never_copies_provider_details(self):
        self.flow.remove.side_effect = RuntimeError("sensitive")
        first, _ = await self.execute()
        self.assertEqual(first["cleanup_task"], "unknown")
        self.assertNotIn("sensitive", json.dumps(first))

    async def test_cancellation_leaves_only_a_private_unfinalized_checkpoint(self):
        self.flow.configure.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await self.execute()
        self.flow.remove.assert_awaited_once()
        checkpoint = json.loads(self.log.pending.read_text())
        self.assertFalse(checkpoint["finalized"])
        self.assertEqual(checkpoint["attempts"][0]["cleanup_task"], "deleted")
        self.assertFalse((self.directory / "attempts.jsonl").exists())

    async def test_cancellation_during_recording_preserves_release_and_task_cleanup(self):
        async def cancelled(job, drive, save):
            self.flow.task_id = "private-workflow"
            save([dict(job, outcome="cancelled", cleanup_failed=False, usage_complete=False)])
            raise asyncio.CancelledError

        self.attempt = cancelled
        with self.assertRaises(asyncio.CancelledError):
            await self.execute()
        self.flow.remove.assert_awaited_once()
        saved = json.loads(self.log.pending.read_text())["attempts"][0]
        self.assertEqual((saved["outcome"], saved["cleanup_task"]), ("cancelled", "deleted"))
