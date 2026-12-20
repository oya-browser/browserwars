"""Disconnected browser trials are diagnostic even when some usage was measured."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from providers import ADAPTERS, Endpoint
from journal import Journal
from native import block, expand
from runner import _attempt, run
from study import VALID
from workload import digest


class DisconnectTest(unittest.IsolatedAsyncioTestCase):
    """Mock all external boundaries. No browser, provider, model or fixture is started."""

    async def test_disconnect_after_first_call(self):
        async def interrupt(page, http, env, model, prompt, record, first):
            record.update(calls=1, input=10, output=1, model_version="gemini-test")
            raise ConnectionError("synthetic disconnect")

        job = dict(provider="oya", task=41, round=1)
        fake = MagicMock()
        browser = MagicMock(version="123.4", close=AsyncMock())
        fake.chromium.connect_over_cdp = AsyncMock(return_value=browser)
        with (
            patch("runner.session") as create,
            patch("runner.prepare", new_callable=AsyncMock),
            patch("runner.observe", AsyncMock(return_value="test")),
            patch("runner.solve", interrupt),
        ):
            create.return_value.__aenter__.return_value = Endpoint(
                "wss://example.test", startup_parts=dict(persona_ms=0, sdk_start_ms=1)
            )
            row = await _attempt(
                job,
                fake,
                None,
                {
                    "WEBARENA_URL": "https://arena.example.org",
                    "WEBARENA_IMAGE": "test",
                    "WEBARENA_ADMIN_LOGIN": "test",
                },
                {"model": "gemini-test"},
                "test",
                None,
            )
        self.assertEqual((row["persona_ms"], row["sdk_start_ms"]), (0, 1))
        self.assertGreaterEqual(row["cdp_ms"], 0)
        self.assertTrue(row["usage_complete"])
        self.assertNotIn(row["outcome"], VALID)
        self.assertEqual(row["outcome"], "solver_error")
        browser.close.assert_awaited_once()
        create.return_value.__aexit__.assert_awaited_once()


class CancelledAnchorTest(unittest.IsolatedAsyncioTestCase):
    """Cancellation must leave exactly one unscored record with the provider's final cleanup state."""

    async def interrupt(self, during_release):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        plan = dict(study="native", model="test", plan_hash="plan", day="2026-12-18")
        jobs = expand([dict(provider="anchor", task=344, round=1)])
        release = AsyncMock(side_effect=asyncio.CancelledError() if during_release else None)

        async def start(stack, env):
            stack.push_async_callback(release)
            return Endpoint("wss://example.test")

        browser = MagicMock(version="123", close=AsyncMock())
        pw = MagicMock()
        pw.chromium.connect_over_cdp = AsyncMock(return_value=browser)
        journal = Journal(root, plan)
        with (
            patch.dict(ADAPTERS, anchor=start), patch("runner.trial_site"),
            patch("runner.prepare", AsyncMock()), patch("runner.observe", AsyncMock(return_value="test")),
            patch("native.anchor_native.navigate", AsyncMock(side_effect=None if during_release else asyncio.CancelledError())),
            patch("native.extract", AsyncMock(return_value={"answer": "test"})),
        ):
            with self.assertRaises(asyncio.CancelledError):
                await block(jobs, _attempt, pw, None, {}, plan, "prompt", None, checkpoint=journal.checkpoint)
        release.assert_awaited_once()
        self.assertFalse((root / "attempts.jsonl").exists())
        data = json.loads(journal.pending.read_text())
        self.assertFalse(data["finalized"])
        row, = data["attempts"]
        self.assertEqual(row["outcome"], "cancelled")
        self.assertFalse(row["usage_complete"])
        return row

    async def test_release_interruption_retains_uncertain_cleanup_without_a_price(self):
        row = await self.interrupt(during_release=True)
        self.assertTrue(row["cleanup_failed"])
        self.assertIsNone(row["usd"]["hosting"])

    async def test_cancelled_navigation_keeps_the_confirmed_release(self):
        row = await self.interrupt(during_release=False)
        self.assertFalse(row["cleanup_failed"])


class CancelledScriptTest(unittest.IsolatedAsyncioTestCase):
    """Interrupt a live-shaped two-round schedule without starting a site or a browser."""

    async def interrupt(self, fail_write=False):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        jobs = [dict(provider="oya", task=344, round=n) for n in (1, 2)]
        plan = dict(study="script", schedule=jobs, model=None, plan_hash="plan", day="2026-12-15")
        page = MagicMock(evaluate=AsyncMock(side_effect=[0, asyncio.CancelledError()]))
        browser = MagicMock(version="123", close=AsyncMock())
        checkpoint = Journal.checkpoint
        order = []

        def write(journal, rows, finalized=False):
            order.append("checkpoint")
            if fail_write:
                raise OSError("private path")
            checkpoint(journal, rows, finalized)

        with (
            patch("runner.ROOT", root), patch("runner.evaluator"), patch("runner.httpx.AsyncClient"),
            patch("runner.async_playwright") as playwright, patch("runner.trial_site") as site,
            patch("runner.session") as session, patch("runner.prepare", AsyncMock(return_value=page)),
            patch("runner.observe", AsyncMock(return_value="first")), patch.object(Journal, "checkpoint", write),
            patch("script.perf_counter", side_effect=[0, 0.125, 1]),
        ):
            pw = playwright.return_value.__aenter__.return_value
            pw.chromium.connect_over_cdp = AsyncMock(return_value=browser)
            session.return_value.__aenter__.return_value = Endpoint("wss://example.test")
            browser.close.side_effect = lambda: order.append("close")
            session.return_value.__aexit__.side_effect = lambda *_: order.append("stop")
            site.return_value.__aexit__.side_effect = lambda *_: order.append("release")
            with self.assertRaises(asyncio.CancelledError):
                await run(plan, {}, {344: "prompt"})
        session.assert_called_once()
        self.assertEqual(order, ["close", "stop", "release", "checkpoint"])
        directory, = (root / "runs").iterdir()
        self.assertFalse((directory / "attempts.jsonl").exists())
        self.assertFalse((directory / "summary.json").exists())
        return directory / "pending.json"

    async def test_cancellation_saves_only_finished_samples_after_cleanup_and_stops_the_schedule(self):
        recovery = json.loads((await self.interrupt()).read_text())
        self.assertFalse(recovery["finalized"])
        row, = recovery["attempts"]
        self.assertEqual(row.pop("trace_hash"), digest(row))
        self.assertEqual(row["outcome"], "cancelled")
        self.assertFalse(row["cleanup_failed"])
        self.assertEqual(row["roundtrip_samples_ms"], [125])
        self.assertNotIn("roundtrip_ms", row)

    async def test_a_failed_checkpoint_does_not_mask_cancellation_or_expose_error_details(self):
        with patch("sys.stderr") as stderr:
            pending = await self.interrupt(fail_write=True)
        self.assertFalse(pending.exists())
        self.assertIn("Could not save", str(stderr.write.call_args_list))
        self.assertNotIn("private path", str(stderr.write.call_args_list))

    async def test_interrupted_release_is_unconfirmed_and_omits_hosting_cost(self):
        async def respond(*args):
            args[5].update(roundtrip_samples_ms=[125])
            return {"answer": "test"}

        async def cancel_stop():
            asyncio.current_task().cancel()
            await asyncio.sleep(0)

        for phase in ("cdp", "provider", "multiple"):
            release = AsyncMock(side_effect=cancel_stop if phase != "cdp" else None)
            close = AsyncMock(side_effect=asyncio.CancelledError() if phase == "cdp" else None)

            async def start(stack, env):
                if phase == "multiple":
                    stack.push_async_callback(AsyncMock(side_effect=RuntimeError("persona deletion failed")))
                stack.push_async_callback(release)
                return Endpoint("wss://example.test")

            browser = MagicMock(version="123", close=close)
            pw = MagicMock()
            pw.chromium.connect_over_cdp = AsyncMock(return_value=browser)
            plan = dict(study="script", model=None, plan_hash="plan", day="2026-12-15")
            with (
                self.subTest(phase=phase), tempfile.TemporaryDirectory() as folder,
                patch.dict(ADAPTERS, oya=start), patch("runner.trial_site"),
                patch("runner.prepare", AsyncMock()), patch("runner.observe", AsyncMock(return_value="test")),
                patch("runner._ms", return_value=1000),
            ):
                journal = Journal(Path(folder), plan)
                with self.assertRaises(asyncio.CancelledError):
                    trial = _attempt(dict(provider="oya", task=344, round=1), pw, None, {}, plan, "prompt", None,
                                     respond, checkpoint=journal.checkpoint)
                    await asyncio.create_task(trial)
                row, = json.loads(journal.pending.read_text())["attempts"]
                self.assertTrue(row["cleanup_failed"])
                self.assertIsNone(row["usd"]["hosting"])
                release.assert_awaited_once()
