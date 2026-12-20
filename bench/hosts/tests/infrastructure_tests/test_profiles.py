"""Fresh profile ownership across both sessions, with simulated SDK keys and failures."""

import unittest
from contextlib import AsyncExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock

from infrastructure.profiles import Profile


class ProfileTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_profile_uses_same_identity_twice_and_removes_once(self):
        for name, expected in [
            ("oya", "owned"),
            ("browser-use", {"profile_id": "owned"}),
            ("browserbase", {"context": {"id": "owned", "persist": True}}),
            ("kernel", {"profile": {"id": "owned", "save_changes": True}}),
        ]:
            api = AsyncMock()
            api.create.return_value = {"id": "owned"} if name == "oya" else SimpleNamespace(id="owned")
            client = SimpleNamespace(personas=api, contexts=api, profiles=api)
            async with AsyncExitStack() as stack:
                profile = Profile(stack, {})
                for _ in range(2):
                    self.assertEqual(await profile.options(name, client, "project"), expected)
                api.create.assert_awaited_once()
                api.delete.assert_not_called()
            (api.remove if name == "oya" else api.delete).assert_awaited_once_with("owned")

    async def test_steel_requires_a_returned_profile_id(self):
        api = AsyncMock()
        async with AsyncExitStack() as stack:
            profile = Profile(stack, {})
            self.assertEqual(await profile.options("steel", api), {"persist_profile": True})
            with self.assertRaises(ValueError):
                await profile.capture("steel", api, SimpleNamespace(profile_id=None))
        api.profiles.delete.assert_not_called()
        self.assertTrue(profile.record["cleanup_failed"])

    async def test_steel_deletion_timeout_flags_uncertainty(self):
        api = AsyncMock()
        api.profiles.delete.side_effect = TimeoutError()
        async with AsyncExitStack() as stack:
            profile = Profile(stack, {})
            await profile.capture("steel", api, SimpleNamespace(profile_id="owned"))
            self.assertEqual(await profile.options("steel", api), {"profile_id": "owned"})
        self.assertTrue(profile.record["cleanup_failed"])

    async def test_anchor_snapshot_uses_the_live_session_then_reopens_read_only(self):
        api = AsyncMock()
        api.profiles.create_profile.return_value = SimpleNamespace(data=SimpleNamespace(status="success"))
        api.profiles.delete_profile.return_value = SimpleNamespace(data=SimpleNamespace(status="success"))
        async with AsyncExitStack() as stack:
            profile = Profile(stack, {})
            self.assertEqual(await profile.options("anchor", api), {})
            await profile.capture("anchor", api, SimpleNamespace(id="active"))
            api.profiles.create_profile.assert_awaited_once_with(name=profile.name, source="session", session_id="active")
            self.assertEqual(await profile.options("anchor", api), {"profile": {"name": profile.name, "persist": False}})
        api.profiles.delete_profile.assert_awaited_once_with(profile.name)

    async def test_unconfirmed_anchor_profile_deletion_stops_collection(self):
        for status in [None, "failed"]:
            api = AsyncMock()
            api.profiles.create_profile.return_value = SimpleNamespace(data=SimpleNamespace(status="success"))
            api.profiles.delete_profile.return_value = SimpleNamespace(data=SimpleNamespace(status=status))
            async with AsyncExitStack() as stack:
                profile = Profile(stack, {})
                await profile.capture("anchor", api, SimpleNamespace(id="active"))
            self.assertTrue(profile.record["cleanup_failed"])
