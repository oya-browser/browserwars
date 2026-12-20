"""Container ownership, readiness and cancellation checks with an entirely fake Docker CLI."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from constants import ARENA_DIGEST, ARENA_IMAGE, ARENA_ORIGIN
from docker_site import INIT_STATUS, SetupError, fresh_site
from relay import OriginMismatch
from runner import _attempt
from study import exclusions, manifest, missing, validate_live


class SiteTest(unittest.IsolatedAsyncioTestCase):
    """No Docker socket, browser, operator env, or provider is used by this suite."""

    def setUp(self):
        self.enterContext(patch("sys.stderr"))
        self.initializer = AsyncMock(return_value="EXITED 0")
        self.service = AsyncMock(return_value="")
        self.created = []
        self.removed = []
        self.networks = []
        self.enterContext(patch("docker_site.docker_cli", AsyncMock(return_value=("fake",))))
        self.enterContext(patch("docker_site.command", self.command))
        self.ready = self.enterContext(patch("docker_site.ready", AsyncMock(return_value=True)))

    async def command(self, binary, operation, *args, **kwargs):
        self.assertEqual(binary, "fake")
        if operation == "network" and args[0] == "create":
            self.assertIn("browserwars.trial=" + args[-1], args)
            return "a" * 64
        if operation == "network" and args[0] == "rm":
            self.networks.append(args[-1])
        if operation == "exec":
            self.assertNotIn("init", args)
            if args[-1] == INIT_STATUS:
                self.assertEqual(args[1:3], ("python3", "-c"))
                return await self.initializer()
            self.assertEqual(args[-2:], ("env-ctrl", "status"))
            return await self.service()
        if operation == "create":
            self.assertIn("WA_ENV_CTRL_EXTERNAL_SITE_URL=" + ARENA_ORIGIN + "/", args)
            self.assertEqual(args[args.index("--network") + 1], "a" * 64)
            # UUIDs can contain any four digits. Inspect the bindings instead of searching the whole command.
            published = [args[i + 1] for i, arg in enumerate(args) if arg in {"--publish", "-p"}]
            self.assertEqual(published, ["127.0.0.1::80"])
            self.assertFalse(any(arg.startswith(("--publish=", "-p=", "--publish-all")) or arg == "-P" for arg in args))
            self.assertEqual(args[-1], ARENA_IMAGE)
            self.created.append(args[args.index("--name") + 1])
            return str(len(self.created)) * 64
        if operation == "port":
            return "127.0.0.1:12345"
        if operation == "rm":
            self.removed.append(args[-1])
        return ""

    async def test_login_waits_for_successful_cache_initialization(self):
        self.initializer.side_effect = [SetupError(), "RUNNING 0", "EXITED 0"]
        with patch("docker_site.asyncio.sleep", AsyncMock()) as delay:
            delay.side_effect = lambda *_: self.ready.assert_not_awaited()
            async with fresh_site({}):
                self.assertEqual(delay.await_count, 2)
                self.ready.assert_awaited_once()

    async def test_transient_service_failure_retries_only_the_read_only_status_check(self):
        self.service.side_effect = [SetupError(), ""]
        with patch("docker_site.asyncio.sleep", AsyncMock()) as delay:
            async with fresh_site({}):
                self.assertEqual(self.service.await_count, 2)
                self.initializer.assert_awaited_once()
                self.ready.assert_awaited_once()
                delay.assert_awaited_once()

    async def test_unavailable_service_exhausts_reset_budget_without_billing(self):
        self.service.side_effect = SetupError()
        with (
            patch("runner.session") as start,
            patch("docker_site.asyncio.sleep", AsyncMock(side_effect=[None, TimeoutError()])),
        ):
            row = await _attempt(dict(provider="oya", round=1, task=344), None, None, {}, {}, "test", None)
        self.assertEqual(row["outcome"], "setup_error")
        self.assertEqual(self.service.await_count, 2)
        self.ready.assert_not_awaited()
        start.assert_not_called()
        self.assertEqual(self.removed, ["1" * 64])
        self.assertEqual(len(self.networks), 1)

    async def test_failed_or_unknown_initializer_blocks_login_and_releases_the_site(self):
        for status in ("EXITED 1", "FATAL 0", "", "EXITED 0 extra"):
            with self.subTest(status=status):
                self.initializer.return_value = status
                with self.assertRaises(SetupError):
                    async with fresh_site({}):
                        self.fail("failed initialization must never launch a trial")
                self.assertEqual(len(self.removed), len(self.created))
                self.assertEqual(len(self.networks), len(self.created))
                self.ready.assert_not_awaited()

    async def test_cancel_during_initialization_releases_the_site(self):
        self.initializer.side_effect = asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            async with fresh_site({}):
                self.fail("cancelled initialization must never launch a trial")
        self.assertEqual(self.removed, ["1" * 64])
        self.ready.assert_not_awaited()

    async def test_unique_containers_even_on_cancellation(self):
        async with fresh_site({}):
            pass
        with self.assertRaises(asyncio.CancelledError):
            async with fresh_site({}):
                raise asyncio.CancelledError
        self.assertEqual(len(set(self.created)), 2)
        self.assertEqual(self.removed, ["1" * 64, "2" * 64])
        self.assertEqual(self.ready.await_count, 2)
        self.assertEqual(self.networks, ["a" * 64, "a" * 64])

    async def test_transient_dashboard_failure(self):
        self.ready.side_effect = [False, True]
        with patch("docker_site.asyncio.sleep", AsyncMock()) as delay:
            async with fresh_site({}):
                pass
        delay.assert_awaited_once()
        self.assertEqual(self.ready.await_count, 2)

    async def test_uninitialized_origin_is_never_used(self):
        self.ready.side_effect = [OriginMismatch(), True]
        with patch("docker_site.asyncio.sleep", AsyncMock()):
            async with fresh_site({}):
                pass
        self.assertEqual(self.ready.await_count, 2)

    async def test_persistent_origin_mismatch_prevents_billing(self):
        self.ready.side_effect = OriginMismatch()
        with (
            patch("runner.session") as start,
            patch("docker_site.asyncio.sleep", AsyncMock(side_effect=TimeoutError)),
        ):
            row = await _attempt(dict(provider="steel", round=1, task=41), None, None, {}, {}, "test", None)
        self.assertEqual(row["outcome"], "setup_error")
        start.assert_not_called()
        self.assertEqual(self.removed, ["1" * 64])

    async def test_failed_login_stops_before_billing(self):
        self.ready.return_value = False
        with (
            patch("runner.session") as start,
            patch("docker_site.asyncio.sleep", AsyncMock(side_effect=TimeoutError)),
        ):
            row = await _attempt(dict(provider="steel", round=1, task=41), None, None, {}, {}, "test", None)
        self.assertEqual(row["outcome"], "setup_error")
        start.assert_not_called()
        self.assertEqual(self.removed, ["1" * 64])

    async def test_bad_binding_aborts(self):
        async def exposed(*args, **kwargs):
            if args[1] == "port":
                return "0.0.0.0:12345"
            return await self.command(*args, **kwargs)

        with patch("docker_site.command", exposed), self.assertRaises(SetupError):
            async with fresh_site({}):
                self.fail("Invalid binding accepted")
        self.assertEqual(self.removed, ["1" * 64])
        self.ready.assert_not_awaited()

    def test_keys_only_and_optional_region(self):
        providers = ["oya", "steel"]
        self.assertEqual(missing({}, providers), ["GEMINI_API_KEY", "OYA_API_KEY", "STEEL_API_KEY"])
        env = dict.fromkeys(missing({}, providers), "synthetic")
        validate_live(env, providers)
        args = SimpleNamespace(providers=providers, rounds=1, seed=1, tasks=[41])
        plan = manifest(args, env, {41: "test"}, "synthetic")
        self.assertEqual(plan["image_digest"], ARENA_DIGEST)
        self.assertIn("unverified provider regions", exclusions(plan, []))
        self.assertEqual(self.created, [])
        env["WEBARENA_URL"] = "https://fixture.example.org"
        self.assertEqual(missing(env, providers), ["WEBARENA_ADMIN_LOGIN", "WEBARENA_IMAGE"])
        with self.assertRaises(ValueError):
            validate_live(env, providers)
