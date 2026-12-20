"""Exercise the private fixture relay against an in-memory origin only."""

import unittest
from unittest.mock import AsyncMock, patch

import httpx

from constants import ARENA_AUTH, ARENA_ORIGIN
from relay import Relay, client_for, fetch


class RelayTest(unittest.IsolatedAsyncioTestCase):
    """Keep cookies local to each browser and reject external hops."""

    async def test_login_redirect(self):
        calls = []

        async def respond(transport, request):
            calls.append(request)
            if len(calls) == 1:
                return httpx.Response(
                    302, headers={"location": "/admin/dashboard", "set-cookie": "test=123; Path=/"}
                )
            return httpx.Response(200, content=b"dashboard")

        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", respond):
            async with client_for(12345) as client:
                response, cookies = await fetch(
                    client, "GET", ARENA_ORIGIN + "/admin", {ARENA_AUTH: "synthetic"}
                )
        self.assertEqual(response.content, b"dashboard")
        self.assertEqual(cookies, ["test=123; Path=/"])
        self.assertIn(ARENA_AUTH, calls[0].headers)
        self.assertNotIn(ARENA_AUTH, calls[1].headers)
        self.assertEqual(calls[1].headers["cookie"], "test=123")
        self.assertTrue(all(r.url.host == "127.0.0.1" and r.url.port == 12345 for r in calls))
        self.assertTrue(all(r.headers["host"] == "webarena.test" for r in calls))

    async def test_browser_receives_new_dashboard_navigation(self):
        async def redirect(request):
            return httpx.Response(302, headers={"location": "/admin/dashboard?one=1&two=2"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(redirect)) as client:
            response, _ = await fetch(client, "GET", ARENA_ORIGIN + "/admin", {}, navigation=True)
            self.assertIn("url=http://webarena.test/admin/dashboard?one=1&amp;two=2", response.text)
            self.assertNotIn("location", response.headers)

    async def test_redirect_cannot_leave_origin(self):
        async def redirect(request):
            return httpx.Response(302, headers={"location": "https://other.example.org/"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(redirect)) as client:
            with self.assertRaises(ValueError):
                await fetch(client, "GET", ARENA_ORIGIN + "/admin", {})

    async def test_other_sites_blocked(self):
        client = AsyncMock()
        route = AsyncMock()
        route.request.url = "http://webarena.test.example.net/"
        relay = Relay(client)
        await relay.route(route)
        self.assertEqual(relay.snapshot()["denied"], 1)
        self.assertFalse(relay.failed)
        route.abort.assert_awaited_once()
        client.request.assert_not_called()

    async def test_503_invalidates_the_trial(self):
        from contextlib import asynccontextmanager
        from unittest.mock import MagicMock

        from runner import _attempt
        from study import VALID

        async def outage(request):
            return httpx.Response(503)

        async with httpx.AsyncClient(transport=httpx.MockTransport(outage)) as client:
            relay = Relay(client)
            route = MagicMock(fulfill=AsyncMock())
            route.request.url = ARENA_ORIGIN + "/admin"
            route.request.headers = {}
            route.request.method = "GET"
            route.request.post_data_buffer = None
            await relay.route(route)
            self.assertTrue(relay.failed)

            @asynccontextmanager
            async def site(*args):
                yield relay

            with (
                patch("runner.trial_site", site),
                patch("runner.session"),
                patch("runner._drive", AsyncMock(return_value=(None, []))),
            ):
                row = await _attempt(dict(provider="oya", round=1, task=41), None, None, {}, {}, "test", None)
            self.assertEqual(row["outcome"], "relay_error")
            self.assertEqual(row["trial_relay"]["errors"], {"http_5xx": 1})
            self.assertNotIn(row["outcome"], VALID)

    def _route(self):
        from unittest.mock import MagicMock

        route = MagicMock(fulfill=AsyncMock(), abort=AsyncMock())
        route.request.url = ARENA_ORIGIN + "/admin"
        route.request.headers = {}
        route.request.method = "GET"
        route.request.post_data_buffer = None
        route.request.is_navigation_request.return_value = True
        return route

    async def test_snapshot_separates_login_and_fulfillment_without_persisting_request_data(self):
        async def respond(request):
            return httpx.Response(200, headers={"set-cookie": "private=secret"}, content=b"private")

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            relay = Relay(client)
            with patch("relay.perf_counter", side_effect=[0, 10, 10, 10.01]):
                await relay.route(self._route())
            first = relay.snapshot()
            await relay.route(self._route())
        self.assertEqual(first["login_ms"], 10000)
        self.assertEqual(first["max_fulfill_ms"], 10)
        self.assertEqual(first["completed"], 1)
        self.assertEqual(first["peak"], 1)
        self.assertNotIn("max_fetch_ms", first)
        self.assertNotIn("private", str(first))
        self.assertEqual(relay.snapshot()["completed"], 2)

    async def test_fulfillment_failure_is_counted_and_propagated(self):
        route = self._route()
        route.fulfill.side_effect = RuntimeError("private")
        relay = Relay(None)
        with patch("relay.fetch", return_value=(httpx.Response(200), [])):
            with self.assertRaises(RuntimeError):
                await relay.route(route)
        self.assertEqual(relay.snapshot()["errors"], {"fulfill": 1})
        self.assertTrue(relay.failed)
        self.assertEqual(relay.snapshot()["in_flight"], 0)

    async def test_redirect_and_fetch_timeout_are_bounded_failures(self):
        from relay import OriginMismatch

        for failure, label in [(OriginMismatch("private"), "redirect"), (httpx.ReadTimeout("private"), "timeout")]:
            relay = Relay(None)
            route = self._route()
            with patch("relay.fetch", side_effect=failure):
                await relay.route(route)
            route.abort.assert_awaited_once()
            self.assertTrue(relay.failed)
            self.assertEqual(relay.snapshot()["errors"], {label: 1})

    async def test_cancelled_fetch_releases_the_counter_without_swallowing_cancellation(self):
        import asyncio

        relay = Relay(None)
        with patch("relay.fetch", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await relay.route(self._route())
        self.assertEqual(relay.snapshot()["in_flight"], 0)
        self.assertEqual(relay.snapshot()["errors"], {})

    async def test_setup_snapshot_stays_stable_when_another_request_fails_during_the_script(self):
        import asyncio

        pause = asyncio.Event()
        started = asyncio.Event()

        async def respond(*args, **kwargs):
            started.set()
            await pause.wait()
            return httpx.Response(503), []

        relay = Relay(None)
        with patch("relay.fetch", side_effect=respond):
            first = asyncio.create_task(relay.route(self._route()))
            await started.wait()
            setup = relay.snapshot()
            pause.set()
            await relay.route(self._route())
            await first
        self.assertEqual(setup["errors"], {})
        self.assertEqual(setup["in_flight"], 1)
        self.assertEqual(relay.snapshot()["peak"], 2)
        self.assertEqual(relay.snapshot()["completed"], 2)
        self.assertEqual(relay.snapshot()["errors"], {"http_5xx": 2})
