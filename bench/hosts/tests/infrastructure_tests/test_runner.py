"""Fake cloud and CDP seams pin session lifetimes, partial starts and independent storage signals."""

import asyncio
import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

from infrastructure.runner import attempt


class RunnerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pw = MagicMock()
        self.events = []
        self.browser = AsyncMock()
        self.pw.chromium.connect_over_cdp = AsyncMock(return_value=self.browser)
        self.page = AsyncMock()
        self.page.is_closed = MagicMock(return_value=False)
        self.page.evaluate.return_value = True
        self.enter_context(patch("infrastructure.runner.fixture", AsyncMock(return_value=self.page)))
        self.enter_context(patch("infrastructure.runner.session", self.session))
        self.enter_context(patch("asyncio.sleep", AsyncMock()))
        self.fail_release = False

    def enter_context(self, manager):
        self.addCleanup(manager.__exit__, None, None, None)
        return manager.__enter__()

    @asynccontextmanager
    async def session(self, name, env, record, profile=None):
        async def remove(key):
            self.events.append("delete " + key)
        if profile and not profile.key:
            profile.own("owned", remove)
        self.events.append("open")
        try:
            yield MagicMock()
        finally:
            record["cleanup_failed"] = self.fail_release
            self.events.append("release")

    async def test_two_sessions_overlap_until_both_answer(self):
        row = await attempt("concurrency", "steel", self.pw, {})
        self.assertEqual(self.events, ["open", "open", "release", "release"])
        self.assertEqual(row["metrics"]["ready"], 2)
        self.assertIsNotNone(row["metrics"]["all_ready_ms"])

    async def test_early_disconnect_cannot_count_toward_simultaneous_readiness(self):
        first = AsyncMock()
        first.evaluate.side_effect = TimeoutError()
        with patch("infrastructure.runner.fixture", AsyncMock(side_effect=[first, self.page])):
            row = await attempt("concurrency", "steel", self.pw, {})
        self.assertEqual(row["metrics"], dict(ready=1, requested=2, all_ready_ms=None))
        self.assertEqual(self.events, ["open", "open", "release", "release"])

    async def test_partial_start_has_no_all_ready_time_and_no_exception_text(self):
        self.pw.chromium.connect_over_cdp.side_effect = [self.browser, TimeoutError("private ticket")]
        row = await attempt("concurrency", "steel", self.pw, {})
        self.assertEqual(row["metrics"], dict(ready=1, requested=2, all_ready_ms=None))
        self.assertNotIn("ticket", str(row))
        self.assertEqual(self.events.count("release"), 2)

    async def test_persistence_releases_before_reopen_and_deletes_afterward(self):
        self.page.evaluate.side_effect = [None, dict(cookie=True, storage=True), dict(cookie=True, storage=False)]
        row = await attempt("persistence", "oya", self.pw, {})
        self.assertEqual(self.events, ["open", "release", "open", "release", "delete owned"])
        self.assertEqual(row["metrics"], dict(cookie=True, storage=False))

    async def test_unconfirmed_release_or_failed_write_prevents_reopen(self):
        for failed in [True, False]:
            self.events.clear()
            self.fail_release = failed
            self.page.evaluate.side_effect = [None, dict(cookie=failed, storage=True)]
            result = await attempt("persistence", "oya", self.pw, {})
            self.assertEqual(result["outcome"], "unavailable")
            self.assertEqual(self.events, ["open", "release", "delete owned"])

    async def test_cancellation_still_closes_and_releases_before_deletion(self):
        self.page.evaluate.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await attempt("persistence", "oya", self.pw, {})
        self.browser.close.assert_awaited_once()
        self.assertEqual(self.events, ["open", "release", "delete owned"])

    async def test_unconfirmed_creation_requires_dashboard_check(self):
        with patch("infrastructure.runner.session", side_effect=TimeoutError("secret")):
            row = await attempt("idle", "steel", self.pw, {})
        self.assertTrue(row["cleanup_failed"])
        self.assertNotIn("secret", str(row))
