"""Exercise the pinned Oya SDK over a synthetic transport, including failures before CDP handover."""

import asyncio
import json
import unittest
from http import HTTPStatus
from unittest.mock import AsyncMock, patch

import httpx
from oya_browser import OyaError

from providers import session

START = "/api/browsers/start"
DETAIL = "/api/browsers/owned"
CONTROL = "/api/control/sessions/owned"
STOP = "/api/browsers/stop"
FORGET = "/api/personas/person"
TICKET = "wss://example.test/connect?browser=owned&ticket=test"
READY = dict(id="owned", health="ok", cdpUrl=TICKET)
MISSING = HTTPStatus.NOT_FOUND


class CloudStartTest(unittest.IsolatedAsyncioTestCase):
    """An owned session must be released exactly once even if the first readiness request fails."""

    def setUp(self):
        self.paths, self.record = [], {}
        self.start = dict(id="owned", provider="oya-cloud", status="starting")
        self.responses = {START: [self.start], "/api/personas": [{"id": "person"}], STOP: [{"stopped": 1}], FORGET: [{}]}
        self.pause = self.enterContext(patch("oya_start.asyncio.sleep", new_callable=AsyncMock))
        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request", self.reply))

    async def reply(self, request):
        path = request.url.path
        self.paths.append(path)
        if path == START:
            self.assertTrue(request.headers["Idempotency-Key"])
            self.assertEqual(json.loads(request.content), {"profile": "person", "provider": "oya-cloud"})
        if path == STOP:
            self.assertEqual(json.loads(request.content), {"ids": ["owned"]})
        body = self.responses[path].pop(0)
        if isinstance(body, BaseException):
            raise body
        status = body if isinstance(body, HTTPStatus) else HTTPStatus.OK
        return httpx.Response(status, json={} if status != HTTPStatus.OK else body, request=request)

    async def connect(self):
        async with session("oya", {"OYA_API_KEY": "synthetic"}, self.record) as endpoint:
            self.assertEqual(endpoint.oya_session.id, "owned")
            return endpoint.url

    def assert_released(self):
        self.assertEqual(self.paths.count(START), 1)
        self.assertEqual(self.paths.count(STOP), 1)
        self.assertEqual(self.paths[-2:], [STOP, FORGET])
        self.assertFalse(self.record.get("cleanup_failed"))

    async def test_first_connected_detail_supplies_the_only_ticket_without_a_fleet_request(self):
        self.responses[DETAIL] = [READY]
        self.assertEqual(await self.connect(), TICKET)
        self.assertEqual(self.paths, ["/api/personas", START, DETAIL, STOP, FORGET])
        self.pause.assert_not_awaited()

    async def test_missing_disconnected_and_ticketless_records_wait_for_a_connected_browser(self):
        self.responses[DETAIL] = [MISSING, dict(READY, health="dead"), {"id": "owned"}, READY]
        self.responses[CONTROL] = [MISSING, {"state": "starting"}, {"state": "running"}]
        self.assertEqual(await self.connect(), TICKET)
        self.assertEqual(self.pause.await_count, 3)
        self.assertEqual(self.paths.count(CONTROL), 3)
        self.assert_released()

    async def test_failed_control_session_ends_wait_immediately(self):
        self.responses.update({DETAIL: [MISSING], CONTROL: [{"state": "failed"}]})
        with self.assertRaises(OyaError):
            await self.connect()
        self.pause.assert_not_awaited()
        self.assert_released()

    async def test_authorization_error_does_not_start_a_second_poll(self):
        self.responses[DETAIL] = [HTTPStatus.FORBIDDEN]
        with self.assertRaises(OyaError) as error:
            await self.connect()
        self.assertEqual(error.exception.status, HTTPStatus.FORBIDDEN)
        self.assert_released()

    async def test_a_reused_start_is_never_polled_or_stopped_as_ours(self):
        self.start["reused"] = True
        with self.assertRaises(ValueError):
            await self.connect()
        self.assertEqual(self.paths, ["/api/personas", START, FORGET])

    async def test_mismatched_id_reused_record_and_insecure_or_misdirected_tickets_are_refused(self):
        for change in [dict(id="other"), dict(reused=True), dict(cdpUrl="ws://example.test"),
                       dict(cdpUrl=TICKET + "&browser=other"), dict(cdpUrl="wss://example.test/?browser=other")]:
            with self.subTest(change=change):
                self.paths.clear()
                self.responses.update({"/api/personas": [{"id": "person"}], START: [self.start], STOP: [{"stopped": 1}],
                                       FORGET: [{}], DETAIL: [dict(READY, **change)]})
                with self.assertRaises(ValueError):
                    await self.connect()
                self.assert_released()

    async def test_cancellation_releases_only_the_owned_session_before_the_persona(self):
        self.responses[DETAIL] = [asyncio.CancelledError()]
        with self.assertRaises(asyncio.CancelledError):
            await self.connect()
        self.assert_released()

    async def test_expired_readiness_budget_cancels_a_stalled_detail_request(self):
        async def stalled(*args):
            await asyncio.Event().wait()

        with patch("oya_start.STARTUP_TIMEOUT", 0), patch("oya_start._detail", stalled), self.assertRaises(TimeoutError):
            await self.connect()
        self.assert_released()

    async def test_unconfirmed_stop_is_visible_and_persona_removal_is_attempted(self):
        self.responses.update({DETAIL: [READY], STOP: [{"stopped": 0}]})
        await self.connect()
        self.assertTrue(self.record["cleanup_failed"])
        self.assertEqual(self.paths[-2:], [STOP, FORGET])
