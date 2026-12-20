"""SDK contract checks with no paid connections or real files outside temporary scratch."""

import unittest
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from adapters import Artifact
from agent import AbortStudy

STEP = dict(action="click", xpath="//a", el=dict(tag="a", text="Reviews"), name="Reviews", value="")


class ArtifactTest(unittest.IsolatedAsyncioTestCase):
    """Model fallback, a wrong tab and a partial action count are all failures."""

    def setUp(self):
        self.session = SimpleNamespace(
            tabs=AsyncMock(return_value=[dict(url="dashboard", active=True)]),
            url=AsyncMock(return_value="dashboard"),
            play=AsyncMock(),
        )
        self.page = SimpleNamespace(url="dashboard")
        self.endpoint = SimpleNamespace(oya_session=self.session)
        self.sdk = MagicMock()
        self.books = self.sdk.return_value.__aenter__.return_value.playbooks
        self.books.import_ = AsyncMock(
            side_effect=lambda doc, name, overwrite: dict(name=name, steps=len(doc["playbook"]["steps"]))
        )
        self.books.remove = AsyncMock()

    async def trial(self):
        """The playbook lives only for the matched block."""
        with patch("adapters.oya_browser.AsyncOya", self.sdk):
            async with Artifact() as artifact:
                await artifact.save([STEP], dict(provider="oya"), dict(OYA_API_KEY="test"), "Prompt")
                await artifact.replay(self.page, self.endpoint, {})

    async def test_deterministic_success_removes_only_owned_playbook(self):
        self.session.play.return_value = dict(
            steps=1, total=1, fellBack=False, pacing="performance",
            timings=dict(tabCheckMs=1, totalMs=6, steps=[dict(
                step=1, actionMs=3, commands=1, analyses=1, commandMs=2, checkpointMs=1, readinessMs=1
            )]),
        )
        await self.trial()
        name = self.books.import_.await_args.kwargs["name"]
        self.session.play.assert_awaited_once_with(
            name, auto_heal=False, page=self.page, pacing="performance",
            expected_url_hash=sha256(b"dashboard").hexdigest(),
        )
        self.session.tabs.assert_not_awaited()
        self.session.url.assert_not_awaited()
        self.books.remove.assert_awaited_once_with(name)

    async def test_tab_mismatch(self):
        import oya_browser

        self.session.play.side_effect = oya_browser.OyaError("Replay stopped. Activate the expected tab and retry.", 409)
        with self.assertRaisesRegex(AbortStudy, "tab_mismatch"):
            await self.trial()
        self.session.play.assert_awaited_once()
        self.books.remove.assert_awaited_once()

    async def test_reject_fallback(self):
        self.session.play.return_value = dict(steps=1, total=1, fellBack=True, pacing="performance")
        with self.assertRaises(AbortStudy):
            await self.trial()

    async def test_reject_partial(self):
        self.session.play.return_value = dict(steps=0, total=1, fellBack=False, pacing="performance")
        with self.assertRaises(AbortStudy):
            await self.trial()

    async def test_failed_import_never_deletes_unowned_data(self):
        self.books.import_.side_effect = ValueError
        with self.assertRaises(ValueError):
            await self.trial()
        self.books.remove.assert_not_awaited()

    async def test_runtime_receives_only_the_new_connection(self):
        for name in ("browser-use", "browserbase"):
            async with Artifact() as artifact:
                with patch("adapters._bridge", new_callable=AsyncMock) as bridge:
                    await artifact.save([STEP], dict(provider=name), {}, "Prompt")
                    self.assertNotIn("cdp", bridge.await_args.args[1])
                    row = {}
                    await artifact.replay(
                        self.page,
                        SimpleNamespace(
                            url="wss://fresh",
                            headers=None,
                            reconnect=AsyncMock(
                                return_value=SimpleNamespace(url="wss://fresh", headers=None)
                            ),
                        ),
                        row,
                    )
                    self.assertEqual(bridge.await_args.args[1]["cdp"], "wss://fresh")
                    self.assertFalse(row["fallback"])

    async def test_playbook_error_keeps_the_step_without_the_page_text(self):
        import oya_browser

        row = {}
        self.session.play.side_effect = oya_browser.OyaError(
            'Step 3 of 5 (click) failed: no element matching "sensitive"', 422
        )
        with patch("adapters.oya_browser.AsyncOya", self.sdk):
            async with Artifact() as artifact:
                await artifact.save([STEP] * 5, dict(provider="oya"), dict(OYA_API_KEY="test"), "Prompt")
                with self.assertRaisesRegex(AbortStudy, "playbook_failed"):
                    await artifact.replay(self.page, self.endpoint, row)
        self.assertEqual(row["failed_step"], 3)
        self.assertEqual(row["failure_reason"], "missing_target")
        self.assertNotIn("sensitive", str(row))

    async def test_workflow_child_cannot_inherit_keys_or_read_dotenv(self):
        from adapters import _bridge

        with (
            patch.dict("os.environ", {"GEMINI_API_KEY": "sensitive"}),
            patch("asyncio.create_subprocess_exec") as invoke,
        ):
            invoke.return_value.returncode = 0
            await _bridge("browser-use", {})
            env = invoke.await_args.kwargs["env"]
            self.assertEqual(env["PYTHON_DOTENV_DISABLED"], "1")
            self.assertNotIn("GEMINI_API_KEY", env)

    async def test_failed_export_after_timeout_marks_cleanup_uncertain(self):
        row = dict(provider="oya")
        self.books.import_.side_effect = TimeoutError
        self.books.export = AsyncMock(side_effect=TimeoutError)
        with patch("adapters.oya_browser.AsyncOya", self.sdk):
            with self.assertRaises(TimeoutError):
                async with Artifact() as artifact:
                    await artifact.save([STEP], row, dict(OYA_API_KEY="test"), "Prompt")
        self.assertTrue(row["cleanup_failed"])
        self.books.remove.assert_not_awaited()


class SharedScriptTest(unittest.IsolatedAsyncioTestCase):
    """A host with no verified cache of its own replays the runner's script over CDP."""

    async def test_anchor_replays_the_saved_steps_on_the_runner_page(self):
        element = MagicMock(click=AsyncMock())
        page = MagicMock()
        page.locator.return_value = element
        row = {}
        with patch("adapters.asyncio.sleep", AsyncMock()):
            async with Artifact() as artifact:
                await artifact.save([STEP], dict(provider="anchor"), {}, "Prompt")
                await artifact.replay(page, SimpleNamespace(), row)
        page.locator.assert_called_once_with("xpath=//a")
        element.click.assert_awaited_once()
        self.assertEqual((row["replay"], row["fallback"], row["action_count"]), ("completed", False, 1))
