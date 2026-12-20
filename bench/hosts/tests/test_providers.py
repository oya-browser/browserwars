"""Drive the installed Oya SDK against an in-memory transport, never an actual provider."""

import json
import unittest
from http import HTTPStatus
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import anchorbrowser

import providers
from providers import session


class OyaTest(unittest.IsolatedAsyncioTestCase):
    """A startup failure can precede the SDK returning the browser handle."""

    async def test_persona_and_browser_start_are_measured_inside_the_same_owned_session(self):
        requests = []

        async def reply(transport, request):
            requests.append(request)
            body = {
                "/api/personas": dict(id="person"),
                "/api/browsers/start": dict(provider="oya-cloud", id="owned", status="ready", cdpUrl="wss://example.test"),
                "/api/browsers/stop": dict(stopped=1),
                "/api/personas/person": {},
            }[request.url.path]
            return httpx.Response(200, json=body, request=request)

        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", reply), \
             patch("providers.perf_counter", side_effect=[0, 0.1, 1, 1.9, 2, 2.2]):
            async with session("oya", {"OYA_API_KEY": "synthetic", "GEMINI_API_KEY": "model-test"}, {}) as endpoint:
                self.assertEqual(endpoint.startup_parts, dict(persona_ms=100, sdk_start_ms=900))
        self.assertEqual([r.url.path for r in requests], [
            "/api/personas", "/api/browsers/start", "/api/browsers/stop", "/api/personas/person",
        ])
        self.assertFalse(any("X-Oya-Llm-Api-Key" in r.headers for r in requests))

    async def test_timeout_releases_only_new_id(self):
        stopped, personas = [], []

        async def reply(transport, request):
            match request.url.path:
                case "/api/personas":
                    personas.append(json.loads(request.content))
                    body = dict(id="synthetic-persona")
                case "/api/personas/synthetic-persona":
                    personas.append(request.method)
                    body = {}
                case "/api/browsers/start":
                    personas.append(json.loads(request.content)["profile"])
                    body = dict(provider="oya-cloud", id="synthetic-owned", status="starting")
                case "/api/browsers/synthetic-owned":
                    raise TimeoutError("simulated poll timeout")
                case "/api/browsers/stop":
                    stopped.append(json.loads(request.content))
                    body = {"stopped": 1}
                case _:
                    raise AssertionError("unexpected request")
            return httpx.Response(200, json=body, request=request)

        record = {}
        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", reply):
            with self.assertRaises(TimeoutError):
                async with session("oya", {"OYA_API_KEY": "synthetic"}, record):
                    self.fail("unready session was accepted")
        self.assertEqual(stopped, [{"ids": ["synthetic-owned"]}])
        self.assertEqual(record, {})
        # The session runs with no proxy, like the other hosts, on an identity removed afterwards.
        self.assertEqual(
            personas, [dict(name="browserwars", proxy={"direct": True}), "synthetic-persona", "DELETE"]
        )

    async def test_browser_use_mints_a_new_ticket_for_the_workflow_connection(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock

        with patch("providers.browser_use_sdk.v4.AsyncBrowserUse") as sdk:
            client = sdk.return_value.__aenter__.return_value.browsers
            client.create = AsyncMock(return_value=SimpleNamespace(id="owned"))
            client.connect = AsyncMock(
                side_effect=[SimpleNamespace(url="wss://" + t, headers=None) for t in ("first", "second")]
            )
            client.stop = AsyncMock()
            async with session("browser-use", {"BROWSER_USE_API_KEY": "dummy"}, {}) as endpoint:
                self.assertEqual(endpoint.url, "wss://first")
                self.assertEqual((await endpoint.reconnect()).url, "wss://second")
            client.stop.assert_awaited_once_with("owned")

    async def test_kernel_playwright_request_uses_full_solve_budget(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from constants import TIMEOUT

        with patch("providers.kernel.AsyncKernel") as sdk:
            browsers = sdk.return_value.__aenter__.return_value.browsers
            browsers.create = AsyncMock(
                return_value=SimpleNamespace(session_id="owned", cdp_ws_url="wss://test")
            )
            browsers.delete_by_id = AsyncMock()
            browsers.playwright.execute = AsyncMock()
            async with session("kernel", {"KERNEL_API_KEY": "test"}, {}) as ep:
                await ep.execute("return 1")
            browsers.playwright.execute.assert_awaited_once_with(
                "owned", code="return 1", timeout_sec=TIMEOUT, timeout=TIMEOUT
            )


class AnchorTest(unittest.IsolatedAsyncioTestCase):
    """Anchor records, traces and proxies by default; the benchmark runs a plain browser on every host."""

    def sdk(self, url):
        sdk = self.client = MagicMock()
        self.sessions = sdk.return_value.__aenter__.return_value.sessions
        self.sessions.create_session = AsyncMock(return_value=MagicMock(data=MagicMock(id="owned", cdp_url=url)))
        self.sessions.delete_session = AsyncMock(return_value=MagicMock(data=MagicMock(status="success")))
        return sdk

    async def test_uncertain_anchor_release_flags_cleanup(self):
        for status in [None, "failed", "success"]:
            record = {}
            with patch("providers.anchorbrowser.AsyncAnchorbrowser", self.sdk("wss://test.example")):
                self.sessions.delete_session.return_value.data.status = status
                async with session("anchor", {"ANCHORBROWSER_API_KEY": "fake"}, record):
                    pass
            self.assertEqual(record.get("cleanup_failed", False), status != "success")

    async def test_rejected_startup_exposes_only_the_status_and_never_retries(self):
        response = httpx.Response(HTTPStatus.PAYMENT_REQUIRED, request=httpx.Request("POST", "https://test.example"))
        with patch("providers.anchorbrowser.AsyncAnchorbrowser", self.sdk("wss://test.example")):
            self.sessions.create_session.side_effect = anchorbrowser.APIStatusError("private", response=response, body=None)
            with self.assertRaisesRegex(providers.AbortStudy, "^anchor_start_http_402$"):
                async with session("anchor", {"ANCHORBROWSER_API_KEY": "private"}, {}):
                    self.fail("an unpaid session started")
            self.sessions.create_session.assert_awaited_once()
            self.sessions.delete_session.assert_not_awaited()

    async def test_a_plain_browser_is_requested_and_released(self):
        with patch("providers.anchorbrowser.AsyncAnchorbrowser", self.sdk("wss://test.example/?apiKey=private")):
            async with session("anchor", {"ANCHORBROWSER_API_KEY": "private"}, {}) as endpoint:
                self.assertNotIn("private", repr(endpoint))
        sent = self.sessions.create_session.await_args.kwargs
        off = {"active": False}
        self.assertEqual((sent["session"]["proxy"], sent["session"]["recording"]), (off, off))
        self.assertEqual(sent["session"]["timeout"], {"max_duration": 4})
        self.assertEqual(sent["browser"]["viewport"], providers.VIEWPORT)
        extras = ("headless", "tracing", "adblock", "popup_blocker", "captcha_solver", "extra_stealth")
        self.assertEqual({sent["browser"][k]["active"] for k in extras}, {False})
        # The key must go to Anchor's own API whatever ANCHORBROWSER_BASE_URL says in the environment.
        self.assertEqual(self.client.call_args.kwargs["base_url"], "https://api.anchorbrowser.io")
        self.sessions.delete_session.assert_awaited_once_with("owned")

    async def test_an_unencrypted_cdp_address_is_refused_and_the_session_still_released(self):
        with patch("providers.anchorbrowser.AsyncAnchorbrowser", self.sdk("ws://example.com/devtools")):
            with self.assertRaisesRegex(ValueError, "Missing secure CDP endpoint"):
                async with session("anchor", {"ANCHORBROWSER_API_KEY": "private"}, {}):
                    self.fail("plain-text CDP was accepted")
        self.sessions.delete_session.assert_awaited_once_with("owned")


class BillingClockTest(unittest.IsolatedAsyncioTestCase):
    """The billing clock stops when the vendor releases the browser, for every host alike."""

    async def test_runner_housekeeping_after_release_is_not_billed(self):
        from runner import _attempt

        async def slow_cleanup(*_):
            endpoint.after_release_ms.append(5_000)  # five seconds deleting the runner's own identity

        endpoint = providers.Endpoint("wss://example.test")
        fake = MagicMock()
        fake.chromium.connect_over_cdp = AsyncMock(return_value=MagicMock(version="1.0", close=AsyncMock()))
        session = MagicMock()
        session.return_value.__aenter__ = AsyncMock(return_value=endpoint)
        session.return_value.__aexit__ = AsyncMock(side_effect=slow_cleanup)

        async def answer(*_):
            return {"task_type": "RETRIEVE"}

        with (
            patch("runner.session", session),
            patch("runner.prepare", new_callable=AsyncMock),
            patch("runner.observe", AsyncMock(return_value="page")),
            patch("runner.grade", return_value="pass"),
            patch("runner._ms", return_value=7_000),
        ):
            row = await _attempt(dict(provider="oya", task=344, round=1), fake, None,
                                 {"WEBARENA_URL": "https://arena.example.org", "WEBARENA_IMAGE": "t",
                                  "WEBARENA_ADMIN_LOGIN": "t"}, {"model": None, "study": "script"}, "p", None, answer)
        self.assertEqual(row["cloud_ms"], 2_000)


class OyaOriginTest(unittest.IsolatedAsyncioTestCase):
    """OYA_ORIGIN measures an unreleased Oya server without changing how production is called."""

    def test_production_is_the_default(self):
        from constants import OYA_PROD_ORIGIN, oya_origin

        self.assertEqual(oya_origin({}), OYA_PROD_ORIGIN)
        self.assertEqual(oya_origin({"OYA_ORIGIN": "http://localhost:3100/"}), "http://localhost:3100")

    async def test_a_local_server_lends_its_connected_browser_over_loopback(self):
        seen = []

        async def reply(transport, request):
            seen.append((request.url.host, request.url.path, json.loads(request.content or b"{}")))
            match request.url.path:
                case "/api/personas":
                    body = dict(id="synthetic-persona")
                case "/api/personas/synthetic-persona":
                    body = {}
                case "/api/browsers/start":
                    body = dict(provider="desktop", id="borrowed", status="ready", reused=True,
                                cdpUrl="ws://localhost:3100/connect?ticket=t")
                case _:
                    body = {}
            return httpx.Response(200, json=body, request=request)

        env = {"OYA_API_KEY": "synthetic", "OYA_ORIGIN": "http://localhost:3100"}
        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", reply):
            async with session("oya", env, {}) as endpoint:
                self.assertTrue(endpoint.url.startswith("ws://localhost:3100/"))
        start = next(body for host, path, body in seen if path == "/api/browsers/start")
        self.assertNotIn("provider", start)
        self.assertEqual({host for host, *_ in seen}, {"localhost"})

    async def test_an_unencrypted_remote_cdp_address_is_refused(self):
        async def remote(stack, env):
            return providers.Endpoint("ws://example.com/devtools")

        with patch.dict(providers.ADAPTERS, {"oya": remote}):
            with self.assertRaisesRegex(ValueError, "Missing secure CDP endpoint"):
                async with session("oya", {}, {}):
                    self.fail("plain-text remote CDP was accepted")
