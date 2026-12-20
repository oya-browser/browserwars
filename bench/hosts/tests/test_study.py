"""Offline tests use fake sessions and synthetic metadata. Never load the operator's .env."""

import json
import unittest
from contextlib import ExitStack
from unittest.mock import AsyncMock, MagicMock, patch

from agent import AbortStudy, account
from constants import KEYS
from providers import session
from study import missing, origin_of, schedule, summarize
from workload import tasks


class StudyTest(unittest.TestCase):
    """Pin fairness rules independently of any provider account."""

    def setUp(self):
        providers = list(KEYS)
        jobs = schedule(providers, [41], 5, 42)
        self.plan = {"providers": providers, "schedule": jobs}
        self.rows = [
            dict(
                job,
                outcome="pass",
                input=10,
                output=2,
                usage_complete=True,
                cleanup_failed=False,
                startup_ms=100,
                completion_ms=5,
                browser_build="123",
                model_version="gemini-test",
                start_hash="same",
            )
            for job in jobs
        ]

    def test_rotations(self):
        # Every provider leads a task once only when the rounds are a multiple of the provider count.
        jobs = schedule(list(KEYS), [41], len(KEYS), 42)
        self.assertEqual(set(KEYS), {job["provider"] for job in jobs[:: len(KEYS)]})

    def test_failed_attempts_count_toward_tokens(self):
        self.rows[0]["outcome"] = "timeout"
        stats = summarize(self.plan, self.rows)["providers"]
        self.assertEqual(stats[self.rows[0]["provider"]]["tokens_per_success"], 15)
        self.assertTrue(all(row["matched_successes"] == 4 for row in stats.values()))

    def test_unmatched_startup_time_is_omitted(self):
        self.rows[0]["outcome"] = "fail"
        for row in self.rows:
            row["startup_ms"] = row["round"] * 100
        stats = summarize(self.plan, self.rows)["providers"]
        self.assertTrue(all(row["startup_ms"] == 350 for row in stats.values()))

    def test_mismatched_controls(self):
        for key in ("browser_build", "model_version", "start_hash"):
            rows = [dict(self.rows[0], **{key: "other"}), *self.rows[1:]]
            self.assertTrue(summarize(self.plan, rows)["exclusions"])

    def test_usage(self):
        row = {"usage_complete": True, "input": 0, "output": 0}
        account(row, {"modelVersion": "v", "usageMetadata": {"promptTokenCount": 8, "totalTokenCount": 11}})
        self.assertEqual((row["input"], row["output"]), (8, 3))
        account(row, {"modelVersion": "v"})
        self.assertFalse(row["usage_complete"])
        with self.assertRaises(AbortStudy):
            account(row, {"modelVersion": "different"})

    def test_no_secrets_in_prerequisite_report(self):
        self.assertNotIn("private", json.dumps(missing({"GEMINI_API_KEY": "private"}, list(KEYS))))

    def test_local_origins_rejected(self):
        for url in (
            "http://example.org",
            "https://localhost:7780",
            "https://127.0.0.1",
            "https://key@example.org",
        ):
            with self.assertRaises(ValueError):
                origin_of({"WEBARENA_URL": url})

    def test_public_tasks(self):
        cases, _ = tasks()
        self.assertIn(41, cases)
        self.assertNotIn("expected", cases[41])


class ProvidersTest(unittest.IsolatedAsyncioTestCase):
    """Patch SDK constructors before connecting. Exercise cleanup even on failed CDP attach."""

    async def test_every_provider(self):
        clients = {
            "oya": "oya_browser.AsyncOya",
            "browser-use": "browser_use_sdk.v4.AsyncBrowserUse",
            "browserbase": "browserbase.AsyncBrowserbase",
            "steel": "steel.AsyncSteel",
            "kernel": "kernel.AsyncKernel",
            "anchor": "anchorbrowser.AsyncAnchorbrowser",
        }
        for name, path in clients.items():
            with self.subTest(name=name), ExitStack() as stack:
                sdk = stack.enter_context(patch(path))
                client = sdk.return_value.__aenter__.return_value
                host = MagicMock(reused=False, provider="oya-cloud", id="x", session_id="x")
                host.cdp_url = host.connect_url = host.cdp_ws_url = "wss://test.example"
                client.browsers.create = AsyncMock(return_value=host)
                client.browsers.connect = AsyncMock(
                    return_value=MagicMock(url="wss://test.example", headers={})
                )
                client.sessions.create = AsyncMock(return_value=host)
                client.sessions.create_session = AsyncMock(return_value=MagicMock(data=host))
                release = AsyncMock()
                host.stop = client.sessions.release = client.sessions.update = release
                if name == "oya":
                    client.personas.create = AsyncMock(return_value={"id": "person"})
                    client._http.request = AsyncMock(return_value=dict(
                        id=host.id, status="ready", provider=host.provider, cdpUrl=host.cdp_url
                    ))
                    client.browser.stop = release
                    release.return_value = {"stopped": 1}
                if name == "anchor":
                    release.return_value = MagicMock(data=MagicMock(status="success"))
                client.sessions.delete_session = release
                client.browsers.stop = client.browsers.delete_by_id = release
                env = dict.fromkeys(KEYS[name], "private")
                record = {}
                with self.assertRaises(RuntimeError):
                    async with session(name, env, record) as endpoint:
                        self.assertNotIn("private", repr(endpoint))
                        raise RuntimeError("simulated connection failure")
                release.assert_awaited_once()
                self.assertEqual(record, {})

    async def test_browser_use_ticket_and_release(self):
        for mode in ("valid", "insecure", "error"):
            with self.subTest(mode=mode), patch("browser_use_sdk.v4.AsyncBrowserUse") as sdk:
                client = sdk.return_value.__aenter__.return_value.browsers
                client.create = AsyncMock(
                    return_value=MagicMock(id="owned", cdp_url="https://discovery.example")
                )
                headers = {"Authorization": "synthetic"}
                url = "ws://test.example" if mode == "insecure" else "wss://test.example"
                client.connect = AsyncMock(return_value=MagicMock(url=url, headers=headers))
                client.stop = AsyncMock()
                if mode == "error":
                    client.connect.side_effect = ValueError
                with ExitStack() as stack:
                    if mode != "valid":
                        stack.enter_context(self.assertRaises(ValueError))
                    async with session("browser-use", {"BROWSER_USE_API_KEY": "dummy"}, {}) as endpoint:
                        self.assertEqual(mode, "valid")
                        self.assertEqual(endpoint.headers, headers)
                        self.assertEqual(endpoint.url, url)
                self.assertIs(client.create.await_args.kwargs["allow_resizing"], True)
                client.connect.assert_awaited_once_with("owned")
                client.stop.assert_awaited_once_with("owned")

    async def test_unreleased_session_blocks_reporting(self):
        async def fail(stack, env):
            stack.push_async_callback(AsyncMock(side_effect=TimeoutError))
            raise ValueError("bad endpoint")

        record = {}
        with patch.dict("providers.ADAPTERS", {"oya": fail}), self.assertRaises(ValueError):
            async with session("oya", {}, record):
                self.fail("An invalid endpoint should not escape")
        self.assertTrue(record["cleanup_failed"])
