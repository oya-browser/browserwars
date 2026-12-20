"""A provider-managed demonstration is completed only on the original agent's graded success."""

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import anchorbrowser
import httpx

from agent import AbortStudy
from anchor_demo import Demonstration
from hosted import HostedAccess
from runner import _attempt


class DemonstrationTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events = []
        self.answer = "pass"
        self.receipt = dict(session_id="owned", task_id="pilot")
        self.fixture = HostedAccess("synthetic")
        self.interrupt_completion = False
        self.key = "synthetic"
        http = await self.enterAsyncContext(httpx.AsyncClient(transport=httpx.MockTransport(self.respond)))
        client = anchorbrowser.AsyncAnchorbrowser(api_key=self.key, http_client=http, max_retries=0)
        self.demo = Demonstration(await self.enterAsyncContext(client), "read", MagicMock())

    async def respond(self, req):
        path = req.url.path
        self.events.append(path)
        ids = dict(session_id="owned", task_id="pilot")
        if path.endswith("/demonstrations/"):
            self.assertEqual(json.loads(req.content)["task_description"], "read")
            return httpx.Response(200, json=dict(self.receipt, share_url="unused"))
        if path.endswith("/complete"):
            if self.interrupt_completion:
                raise httpx.ReadTimeout("private")
            return httpx.Response(200, json=dict(ids, status="processing"))
        if path.endswith("/stop"):
            return httpx.Response(200, json={"success": True})
        return httpx.Response(200, json=dict(ids, status="completed"))

    async def first(self):
        """Keep the production attempt function and ordering, faking only external work."""
        def grade(*_):
            self.events.append("grade")
            return self.answer

        with (patch("runner.trial_site") as site, patch("runner._drive", AsyncMock(return_value=({"answer": 1}, []))),
              patch("runner.grade", grade)):
            site.return_value.__aenter__.return_value = self.fixture
            return await _attempt(dict(provider="anchor", arm="generate", task=344), None, None,
                                  {"ANCHORBROWSER_API_KEY": self.key}, {"study": "anchor-automation"},
                                  "prompt", None, demonstration=self.demo.session)

    async def test_grade_precedes_completion_and_generation_only_polls(self):
        row = await self.first()
        self.assertEqual(row["demonstration"], "submitted")
        await self.demo.generate("read")
        self.assertEqual(self.events, ["/v1/demonstrations/", "grade",
                                       "/v1/demonstrations/owned/recording/complete", "/v1/demonstrations/owned"])
        for private in ("owned", "synthetic", "unused", "pilot"):
            self.assertNotIn(private, json.dumps(row))

    async def test_failed_grade_stops_without_submitting(self):
        self.answer = "fail"
        self.assertEqual((await self.first())["outcome"], "fail")
        self.assertEqual(self.events, ["/v1/demonstrations/", "grade", "/v1/demonstrations/owned/stop"])

    async def test_lost_fixture_stops_recording_even_when_the_answer_passes(self):
        self.fixture.failed = True
        self.assertEqual((await self.first())["outcome"], "hosted_site_error")
        self.assertEqual(self.events[-1], "/v1/demonstrations/owned/stop")
        self.assertFalse(any(path.endswith("/complete") for path in self.events))

    async def test_task_receipt_without_session_keeps_release_unconfirmed(self):
        self.receipt.pop("session_id")
        row = await self.first()
        self.assertEqual(row["outcome"], "demo_receipt")
        self.assertEqual(self.demo.task_id, "pilot")
        self.assertTrue(row["cleanup_failed"])
        self.assertEqual(self.events, ["/v1/demonstrations/"])

    async def test_ambiguous_submission_does_not_double_submit_or_lose_the_grade(self):
        self.interrupt_completion = True
        row = await self.first()
        self.assertEqual(row["outcome"], "pass")
        self.assertEqual(row["demonstration"], "unconfirmed")
        with self.assertRaisesRegex(AbortStudy, "demo_incomplete"):
            await self.demo.generate("read")
        self.assertEqual(self.events.count("/v1/demonstrations/owned/recording/complete"), 1)
        self.assertEqual(self.events[-1], "/v1/demonstrations/owned/stop")

    async def test_cancellation_during_navigation_stops_incomplete_recording(self):
        row = dict(arm="generate", cleanup_failed=False)
        with self.assertRaises(asyncio.CancelledError):
            async with self.demo.session("anchor", {"ANCHORBROWSER_API_KEY": self.key}, row):
                raise asyncio.CancelledError
        self.assertTrue(self.demo.ended)
        self.assertEqual(self.events[-1], "/v1/demonstrations/owned/stop")
