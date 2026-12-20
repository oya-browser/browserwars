"""Cloud hosts must render the exact study viewport before any Gemini call."""

import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from agent import prepare
from constants import VIEWPORT
from providers import Endpoint
from runner import _attempt


class ViewportTest(unittest.IsolatedAsyncioTestCase):
    """Simulate a provider whose window dimensions include its toolbar."""

    def setUp(self):
        self.enterContext(patch("agent.asyncio.sleep", AsyncMock()))
        self.context = MagicMock()
        self.browser = MagicMock(
            version="123", new_context=AsyncMock(return_value=self.context), close=AsyncMock()
        )
        self.cdp = AsyncMock()
        self.context.new_cdp_session = AsyncMock(return_value=self.cdp)
        self.page = MagicMock(url="https://arena.example/admin", evaluate=AsyncMock(return_value=[1280, 900]))
        self.context.new_page = AsyncMock(return_value=self.page)
        self.context.route = AsyncMock()
        self.page.locator.return_value.first.wait_for = AsyncMock()
        self.page.goto = AsyncMock()
        self.env = {
            "WEBARENA_URL": "https://arena.example",
            "WEBARENA_IMAGE": "test",
            "WEBARENA_ADMIN_LOGIN": "fixture:test",
        }

    async def test_override_before_navigation(self):
        async def navigate(*args, **kwargs):
            self.cdp.send.assert_awaited_once_with(
                "Emulation.setDeviceMetricsOverride", {**VIEWPORT, "deviceScaleFactor": 1, "mobile": False}
            )

        self.page.goto.side_effect = navigate
        self.assertIs(await prepare(self.browser, self.env, []), self.page)
        self.assertEqual(self.cdp.send.await_count, 2)

    async def test_mismatch_aborts_and_closes(self):
        self.page.evaluate.return_value = [1275, 809]
        pw = MagicMock()
        pw.chromium.connect_over_cdp = AsyncMock(return_value=self.browser)
        with patch("runner.session") as session, patch("runner.solve") as solve, patch("sys.stderr"):
            session.return_value.__aenter__.return_value = Endpoint("wss://example.test")
            row = await _attempt(
                dict(provider="steel", round=1, task=41), pw, None, self.env, {}, "test", None
            )
        self.assertEqual(row["outcome"], "viewport_mismatch")
        self.assertEqual(row["actual_viewport"], [1275, 809])
        self.assertEqual(set(row["readiness_ms"]), {"navigation", "dashboard", "menu", "mask"})
        self.assertIsNone(row["completion_ms"])
        solve.assert_not_called()
        self.browser.close.assert_awaited_once()
        session.return_value.__aexit__.assert_awaited_once()

    async def test_readiness_measures_each_wait_from_its_own_start(self):
        phases = {}
        with patch("agent.perf_counter", side_effect=[1, 3, 4, 5, 6, 9, 10, 10.25]):
            await prepare(self.browser, self.env, [], phases=phases)
        self.assertEqual(phases, {"navigation": 2000, "dashboard": 1000, "menu": 3000, "mask": 250})

    async def test_startup_error_retains_only_the_phases_attempted(self):
        self.page.goto.side_effect = TimeoutError()
        phases = {}
        with patch("agent.perf_counter", side_effect=[1, 4]), self.assertRaises(TimeoutError):
            await prepare(self.browser, self.env, [], phases=phases)
        self.assertEqual(phases, {"navigation": 3000})
