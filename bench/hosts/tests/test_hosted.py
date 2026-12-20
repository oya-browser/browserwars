"""Verify private WebArena trial isolation with fakes only."""

import asyncio
import contextlib
import io
import json
import re
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from agent import AbortStudy, observe, prepare
from constants import (
    ARENA_DIGEST, BUSY_POLL, DASHBOARD_MARKERS, DENIAL_HEADER, HOSTED_ORIGIN, HOSTED_WAIT, LEASE_SECONDS, MS, REQUEST_TIMEOUT, ROOT,
)
from docker_site import SetupError
from fixture import fixture_mode
import hosted
from hosted import COOKIE, HostedAccess, dashboard, hosted_site, ready


class GatewayTests(unittest.IsolatedAsyncioTestCase):
    """No network, Docker daemon, real credentials or model calls."""

    def setUp(self):
        self.access = HostedAccess("a" * 64)

    def test_pinned_mode_rejects_mixed_settings(self):
        env = {
            "WEBARENA_MODE": "hosted",
            "WEBARENA_URL": HOSTED_ORIGIN,
            "WEBARENA_IMAGE": ARENA_DIGEST,
        }
        self.assertEqual(fixture_mode(env), "hosted")
        for overrides in (
            {"WEBARENA_IMAGE": "wrong"},
            {"WEBARENA_ADMIN_LOGIN": "bad"},
            {"WEBARENA_URL": "https://example.org"},
        ):
            with self.assertRaises(ValueError):
                fixture_mode({**env, **overrides})
        self.assertEqual(fixture_mode({"WEBARENA_MODE": "hosted"}), "incomplete")

    async def test_reject_public_dashboard(self):
        with patch("hosted.httpx.AsyncClient") as factory:
            factory.return_value.__aenter__.return_value.get = AsyncMock(return_value=httpx.Response(200))
            with self.assertRaises(SetupError):
                await ready(self.access)

    async def test_a_slow_first_page_is_retried_not_failed(self):
        answers = [httpx.Response(401), httpx.ReadTimeout("slow"), httpx.Response(200, text=DASHBOARD_MARKERS[0])]

        def handle(request):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        factory = lambda **options: CLIENT(transport=httpx.MockTransport(handle), **options)
        with patch("hosted.httpx.AsyncClient", factory), patch("hosted.asyncio.sleep", AsyncMock()):
            await ready(self.access)
        self.assertFalse(answers)

    async def test_never_send_cookie_to_redirect_outside_admin(self):
        requests = []

        def handle(req):
            requests.append(req)
            return httpx.Response(302, headers={"location": "https://other.example/admin"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            with self.assertRaises(SetupError):
                await dashboard(client, self.access)
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].url.host, "webarena.oyabrowser.com")

    def browser_fixture(self):
        """Construct a fake private page with the agreed settings and session controls."""
        context, page = MagicMock(), MagicMock(url=HOSTED_ORIGIN + "/admin/")
        context.new_page = AsyncMock(return_value=page)
        cdp = MagicMock(send=AsyncMock(return_value={"success": True}))
        context.new_cdp_session = AsyncMock(return_value=cdp)
        context.add_cookies = AsyncMock()
        context.route = AsyncMock()
        page.goto = AsyncMock(return_value=MagicMock(status=200))
        page.evaluate = AsyncMock(side_effect=[[1280, 900], ["en-US", "UTC"]])
        page.locator.return_value.first.wait_for = AsyncMock()
        browser = MagicMock(new_context=AsyncMock(return_value=context))
        return browser, context, page, cdp

    async def test_reject_timezone_mismatch_before_scoring(self):
        browser, _, _page, _ = self.browser_fixture()
        env = {"WEBARENA_URL": HOSTED_ORIGIN, "BENCH_TIMEZONE": "America/Los_Angeles"}
        with (
            patch("agent.asyncio.sleep", AsyncMock()),
            self.assertRaisesRegex(AbortStudy, "browser_settings_mismatch"),
        ):
            await prepare(browser, env, [], self.access)
        self.assertEqual(browser.new_context.await_args.kwargs["timezone_id"], env["BENCH_TIMEZONE"])

    async def test_cookie_failure_stops_before_navigation(self):
        browser, _, page, cdp = self.browser_fixture()
        cdp.send.return_value = {"success": False}
        with self.assertRaisesRegex(AbortStudy, "site_cookie_failed"):
            await prepare(browser, {"WEBARENA_URL": HOSTED_ORIGIN}, [], self.access)
        page.goto.assert_not_called()

    async def test_real_browser_requests_even_during_login(self):
        browser, context, page, cdp = self.browser_fixture()
        with patch("agent.asyncio.sleep", AsyncMock()):
            await prepare(browser, {"WEBARENA_URL": HOSTED_ORIGIN}, [], self.access)
        page.locator.assert_any_call("nav.admin__menu:not([data-mage-init])")
        matcher, handler = context.route.await_args.args
        self.assertFalse(matcher(HOSTED_ORIGIN + "/admin"))
        self.assertFalse(matcher(HOSTED_ORIGIN + "/static/main.js"))
        self.assertTrue(matcher(HOSTED_ORIGIN + ".example.org/admin"))
        foreign = AsyncMock()
        await handler(foreign)
        foreign.abort.assert_awaited_once()
        foreign.fulfill.assert_not_called()
        context.add_cookies.assert_not_called()
        (cookie,) = [item.args[1] for item in cdp.send.await_args_list if item.args[0] == "Network.setCookie"]
        self.assertNotIn("domain", cookie)
        self.assertEqual(cookie["path"], "/")
        self.assertEqual(cookie["name"], COOKIE)
        self.assertTrue(cookie["secure"] and cookie["httpOnly"])
        self.assertEqual(cookie["url"], HOSTED_ORIGIN + "/")
        page.goto.assert_awaited_once_with(
            HOSTED_ORIGIN + "/admin", wait_until="domcontentloaded", timeout=REQUEST_TIMEOUT * MS
        )

    async def test_foreign_navigation_cannot_reach_the_model(self):
        page = MagicMock(url="https://other.example/")
        with self.assertRaises(AbortStudy):
            await observe(page, HOSTED_ORIGIN)
        page.locator.assert_not_called()

    async def test_navigation_during_capture_discards_observation(self):
        page = MagicMock(url=HOSTED_ORIGIN + "/admin")

        async def navigate(**kwargs):
            page.url = "https://other.example/"
            return "outside"

        page.locator.return_value.aria_snapshot = navigate
        with self.assertRaises(AbortStudy):
            await observe(page, HOSTED_ORIGIN)

    async def test_late_gateway_failure_invalidates_comparison(self):
        from contextlib import asynccontextmanager

        from runner import VALID, _attempt

        @asynccontextmanager
        async def fake_site(*args):
            yield self.access

        async def attempt(*args):
            self.access.capture(MagicMock(url=HOSTED_ORIGIN + "/admin/report", status=502, headers={}))
            return "answer", []

        with (
            patch("runner.trial_site", fake_site),
            patch("runner.session"),
            patch("runner._drive", attempt),
            patch("runner.grade", return_value="fail"),
        ):
            row = await _attempt(
                {"provider": "oya", "task": 41, "round": 1},
                None,
                None,
                {},
                {},
                "question",
                None,
            )
        self.assertEqual(row["outcome"], "hosted_site_error")
        self.assertNotIn(row["outcome"], VALID)


SECRET, KEY = "5" * 64, "c" * 64
GRANT = {"ready": True, "key": KEY, "image": ARENA_DIGEST}
INFRA = ROOT.parents[1] / "infra" / "webarena"
CLIENT = httpx.AsyncClient
SLEEP = asyncio.sleep


class ControlTests(unittest.IsolatedAsyncioTestCase):
    """The lease client against a scripted control service: no network, no real waiting."""

    def setUp(self):
        self.requests, self.clock, self.printed = [], 0.0, io.StringIO()
        self.enterContext(contextlib.redirect_stderr(self.printed))
        self.enterContext(patch("hosted.asyncio.sleep", self.sleep))
        self.enterContext(patch("hosted.clock", lambda: self.clock))
        self.ready = self.enterContext(patch("hosted.ready", AsyncMock()))

    async def sleep(self, seconds):
        self.clock += seconds

    def serve(self, acquire, status=None, release=204):
        """Answer acquire calls from a list (the last answer repeats), then status and release."""
        answers = {"acquire": list(acquire), "status": [status or httpx.Response(200, json=GRANT)],
                   "release": [httpx.Response(release)]}

        def handle(request):
            self.requests.append(request)
            queue = answers[request.url.path.rsplit("/", 1)[-1]]
            if isinstance(queue[0], Exception):
                raise queue[0]
            return queue.pop(0) if len(queue) > 1 else queue[0]

        factory = lambda **options: CLIENT(transport=httpx.MockTransport(handle), **options)
        self.enterContext(patch("hosted.httpx.AsyncClient", factory))

    def sent(self, action):
        return [r for r in self.requests if r.url.path == "/trial/" + action]

    async def fails(self, message):
        with self.assertRaises(SetupError) as raised:
            async with hosted_site():
                self.fail("must not launch")
        self.assertEqual(str(raised.exception), message)
        self.ready.assert_not_awaited()

    async def test_a_free_site_is_reserved_checked_and_released(self):
        self.serve([httpx.Response(201, json={"secret": SECRET})])
        async with hosted_site() as access:
            self.assertEqual(access.key, KEY)
            self.assertFalse(self.sent("release"))
        self.ready.assert_awaited_once()
        lines = self.printed.getvalue().splitlines()
        self.assertEqual(lines, [hosted.RESERVING, hosted.READY, hosted.RELEASED])

    async def test_a_busy_site_is_waited_for_and_announced_once(self):
        busy = httpx.Response(409, text="Site in use.")
        self.serve([busy, busy, httpx.Response(201, json={"secret": SECRET})])
        async with hosted_site():
            pass
        self.assertEqual(self.printed.getvalue().count(hosted.WAITING), 1)
        self.assertEqual(self.clock, 2 * BUSY_POLL)

    async def test_a_rate_limit_counts_as_busy(self):
        self.serve([httpx.Response(429), httpx.Response(201, json={"secret": SECRET})])
        async with hosted_site() as access:
            self.assertEqual(access.key, KEY)

    async def test_the_key_is_awaited_while_the_site_resets(self):
        self.serve([httpx.Response(201, json={"secret": SECRET})], httpx.Response(200, json={"ready": False}))
        with patch("hosted.RESET_TIMEOUT", 0.05), patch("hosted.asyncio.sleep", lambda seconds: SLEEP(0.01)):
            await self.fails(hosted.NOT_READY)
        self.assertGreater(len(self.sent("status")), 1)
        self.assertEqual(len(self.sent("release")), 1)

    async def test_waiting_reports_each_minute_and_stops_at_the_bound(self):
        self.serve([httpx.Response(409)])
        await self.fails(hosted.STAYED_BUSY)
        self.assertGreaterEqual(self.clock, HOSTED_WAIT)
        lines = self.printed.getvalue().splitlines()
        self.assertEqual(lines.count(hosted.STILL_WAITING.format(12)), 1)
        self.assertEqual(len(lines), 1 + HOSTED_WAIT // 60)
        self.assertFalse(self.sent("status") or self.sent("release"))

    async def test_an_unreachable_or_broken_control_service_starts_no_browser(self):
        for answer, message in (
            (httpx.ConnectError("down"), hosted.UNREACHABLE),
            (httpx.Response(503, text="Unavailable."), hosted.CONTROL_FAILED),
            (httpx.Response(201, text="<html>"), hosted.CONTROL_FAILED),
            (httpx.Response(201, json={"secret": "short"}), hosted.CONTROL_FAILED),
        ):
            with self.subTest(message=message):
                self.serve([answer])
                await self.fails(message)

    async def test_a_refused_or_malformed_grant_releases_the_site(self):
        for status, message in (
            (httpx.Response(403, text="Forbidden."), hosted.CONTROL_FAILED),
            (httpx.Response(200, json={"ready": True, "key": "bad", "image": ARENA_DIGEST}), hosted.CONTROL_FAILED),
            (httpx.Response(200, json={**GRANT, "image": "sha256:other"}), hosted.IMAGE_DIFFERS),
        ):
            with self.subTest(message=message):
                self.requests.clear()
                self.serve([httpx.Response(201, json={"secret": SECRET})], status)
                await self.fails(message)
                self.assertEqual(len(self.sent("release")), 1)

    async def test_the_site_is_released_when_the_trial_raises_or_is_cancelled(self):
        for error in (RuntimeError("trial"), asyncio.CancelledError()):
            self.requests.clear()
            self.serve([httpx.Response(201, json={"secret": SECRET})], release=403)
            with self.assertRaises(type(error)):
                async with hosted_site():
                    raise error
            self.assertEqual(len(self.sent("release")), 1)
            self.assertIn(hosted.RELEASE_FAILED, self.printed.getvalue())

    async def test_control_requests_carry_the_secret_or_nothing(self):
        self.serve([httpx.Response(201, json={"secret": SECRET})])
        with patch.dict("os.environ", {"OYA_API_KEY": "provider-key", "HTTPS_PROXY": "http://proxy.invalid"}):
            async with hosted_site():
                pass
        self.assertEqual([r.url.path for r in self.requests], ["/trial/acquire", "/trial/status", "/trial/release"])
        for request in self.requests:
            self.assertEqual(request.url.host, "webarena.oyabrowser.com")
            self.assertFalse({"cookie", "authorization"} & set(request.headers))
            self.assertIn(json.loads(request.content), ({}, {"secret": SECRET}))

    def test_only_the_gateway_marker_counts_as_a_lost_lease(self):
        access = HostedAccess(KEY)
        access.capture(MagicMock(url=HOSTED_ORIGIN + "/admin/x", status=403, headers={}))
        access.capture(MagicMock(url="https://other.example/", status=403, headers={DENIAL_HEADER: "denied"}))
        self.assertFalse(access.failed)
        for _ in range(2):
            access.capture(MagicMock(url=HOSTED_ORIGIN + "/admin/x", status=403, headers={DENIAL_HEADER: "denied"}))
        self.assertTrue(access.failed)
        self.assertEqual(self.printed.getvalue().count(hosted.LEASE_ENDED), 1)

    def test_runner_and_site_agree_on_lease_cookie_and_marker(self):
        control, gateway = ((INFRA / name).read_text() for name in ("control.mjs", "gateway.mjs"))
        granted = int(re.search(r"LEASE_MS = ([\d_]+)", control)[1].replace("_", ""))
        self.assertEqual(granted, LEASE_SECONDS * MS)
        self.assertIn(f"'{COOKIE}'", gateway)
        self.assertIn(f"'{DENIAL_HEADER}'", gateway)
