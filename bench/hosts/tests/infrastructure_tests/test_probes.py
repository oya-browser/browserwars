"""Test the local fixture boundary and integrity rules without connecting a browser."""

import base64
import unittest
from hashlib import sha256
from unittest.mock import AsyncMock, MagicMock, patch

from infrastructure import probes


class ProbeTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_intercepted_fixture_get_is_fulfilled(self):
        browser = MagicMock()
        page = AsyncMock(url=probes.ORIGIN)
        page.set_default_timeout = MagicMock()
        browser.contexts = [AsyncMock()]
        browser.contexts[0].new_page.return_value = page
        self.assertIs(await probes.fixture(browser), page)
        handler = page.route.call_args.args[1]
        for url, method in [(probes.ORIGIN, "GET"), (probes.ORIGIN, "POST"), ("https://elsewhere.test", "GET")]:
            route = AsyncMock()
            route.request.url, route.request.method = url, method
            await handler(route)
            self.assertEqual(route.fulfill.await_count, int(url == probes.ORIGIN and method == "GET"))
            self.assertEqual(route.abort.await_count + route.fulfill.await_count, 1)

    async def test_transfer_detects_corruption_in_either_direction(self):
        page = MagicMock()
        file = page.locator.return_value = AsyncMock()
        for sent, received in [(True, False), (False, True), (True, True)]:
            file.evaluate.side_effect = [
                sha256(probes.PAYLOAD if sent else b"x").hexdigest(),
                base64.b64encode(probes.PAYLOAD if received else b"x"),
            ]
            with patch("infrastructure.probes.perf_counter", side_effect=[1, 2, 3, 5]):
                result = await probes.transfer(page)
            self.assertEqual(result, dict(upload_intact=sent, download_intact=received, upload_ms=1000, download_ms=2000))

    async def test_failed_frame_does_not_hide_an_independent_shadow_result(self):
        page = MagicMock()
        page.locator.return_value = AsyncMock()
        page.locator.return_value.text_content.side_effect = ["fixture", "done"]
        page.frame_locator.side_effect = TimeoutError()
        self.assertEqual(await probes.compatibility(page), {"form": True, "frame": None, "shadow": True})

    async def test_idle_sends_only_one_command_and_never_times_a_failed_response(self):
        with patch("asyncio.sleep", new_callable=AsyncMock) as sleep:
            page = AsyncMock()
            page.evaluate.side_effect = [TimeoutError(), True]
            self.assertEqual(await probes.idle(page), dict(alive=False, response_ms=None))
            sleep.assert_awaited_once_with(60)
            page.evaluate.assert_awaited_once()
            self.assertTrue((await probes.idle(page))["alive"])
