"""Check that the Oya replay runs on the controller's page and that only a full, unhealed run counts."""

import unittest
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import AsyncMock

from agent import AbortStudy
from oya_replay import submit


class GuardedTest(unittest.IsolatedAsyncioTestCase):
    """Require the SDK's confirmation of a complete replay with no fallback."""

    def setUp(self):
        self.page = SimpleNamespace(url="https://site.test/session/private")
        self.result = dict(pacing="performance", steps=1, total=1, fellBack=False, healed=False)

    async def test_replays_on_the_controllers_page_behind_the_url_guard_without_healing(self):
        row = {}
        session = SimpleNamespace(play=AsyncMock(return_value=self.result))
        await submit(session, self.page, "menu", 1, row)
        session.play.assert_awaited_once_with(
            "menu", auto_heal=False, page=self.page, pacing="performance",
            expected_url_hash=sha256(self.page.url.encode()).hexdigest(),
        )
        self.assertNotIn("private", str(row))
        self.assertEqual(row["pacing"], "performance")
        self.assertIn("replay_request_ms", row)

    async def test_no_retry_or_credit_for_an_unconfirmed_run(self):
        for change in [dict(pacing="human"), dict(fellBack=True), dict(total=2), dict(steps="1")]:
            session = SimpleNamespace(play=AsyncMock(return_value=self.result | change))
            with self.assertRaisesRegex(AbortStudy, "unconfirmed_replay"):
                await submit(session, self.page, "menu", 1, {})
            session.play.assert_awaited_once()

    async def test_a_page_without_an_address_is_never_replayed_on(self):
        session = SimpleNamespace(play=AsyncMock(return_value=self.result))
        with self.assertRaisesRegex(AbortStudy, "tab_mismatch"):
            await submit(session, SimpleNamespace(url=""), "menu", 1, {})
        session.play.assert_not_awaited()

    async def test_fallback_is_counted_even_when_replay_is_rejected(self):
        for result, expected in [(self.result | dict(fellBack=True), True), (dict(fellBack="private"), None), (None, None)]:
            row = {}
            session = SimpleNamespace(play=AsyncMock(return_value=result))
            with self.assertRaisesRegex(AbortStudy, "unconfirmed_replay"):
                await submit(session, self.page, "menu", 1, row)
            self.assertIs(row.get("fallback"), expected)
            self.assertNotIn("pacing", row)
