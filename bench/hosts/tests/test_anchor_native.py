"""Exercise the native Anchor agent locally through the pinned SDK with synthetic responses."""

import asyncio
import json
import unittest
import warnings
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import anchorbrowser
import httpx

from agent import AbortStudy
from anchor_native import bind_task, navigate
from constants import MAX_CALLS, MODEL_DEFAULT, TIMEOUT
from merge import summarize_host
from native import STAY, report, strategy


def prepared():
    """The single page owned by this fixture is the only allowed target."""
    page = SimpleNamespace(bring_to_front=AsyncMock(), url="https://test.example/admin")
    page.context = SimpleNamespace(pages=[page])
    page.context.browser = SimpleNamespace(contexts=[page.context])
    return page


class AnchorTest(unittest.IsolatedAsyncioTestCase):
    """Requests inherit the existing owned session, timeout and no-retry policy."""

    async def task(self, **overrides):
        agent = dict(model=MODEL_DEFAULT, provider="gemini")
        outcome = dict(status="success", sessionId="owned", agents=[agent], result="private")
        outcome.update(overrides)

        async def reply(request):
            self.assertEqual(request.url.path, "/v1/tools/perform-web-task")
            self.assertEqual(request.url.params["sessionId"], "owned")
            self.assertEqual(request.extensions["timeout"]["read"], TIMEOUT)
            self.assertEqual(json.loads(request.content), {
                "prompt": "read", "model": MODEL_DEFAULT, "provider": "gemini", "max_steps": MAX_CALLS,
                "async": False, "human_intervention": False, "use_action_index_tools": False,
            })
            return httpx.Response(200, json={"data": {"result": outcome}})

        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as http:
            async with anchorbrowser.AsyncAnchorbrowser(api_key="synthetic", http_client=http, max_retries=0) as client:
                return await bind_task(client, "owned")("read", MODEL_DEFAULT)

    async def test_reports_only_the_validated_model_and_status(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            self.assertEqual(await self.task(), (MODEL_DEFAULT, "success"))
        redirected = dict(provider="gemini", model="gemini-3.6-flash")
        self.assertEqual(await self.task(agents=[redirected]), ("gemini-3.6-flash", "success"))

    async def test_wrong_session_missing_agent_or_model_substitution_cannot_count(self):
        for change in (dict(sessionId="foreign"), dict(agents=[]), dict(status="unknown"),
                       dict(agents=[dict(provider="gemini", model="other")])):
            with self.assertRaises(AbortStudy):
                await self.task(**change)

    async def test_a_different_tab_cannot_supply_the_answer(self):
        page = prepared()
        endpoint = SimpleNamespace(anchor_task=AsyncMock())
        page.context.pages.append(SimpleNamespace(url="https://other.example"))
        with self.assertRaisesRegex(AbortStudy, "anchor_page"):
            await navigate(page, endpoint, {}, "read", MODEL_DEFAULT)
        endpoint.anchor_task.assert_not_called()

    async def test_cancellation_is_never_retried(self):
        task = AsyncMock(side_effect=asyncio.CancelledError())
        with self.assertRaises(asyncio.CancelledError):
            await navigate(prepared(), SimpleNamespace(anchor_task=task), {}, "read", MODEL_DEFAULT)
        task.assert_awaited_once()

    async def test_page_and_prompt_match_the_shared_extraction(self):
        page = prepared()
        task = AsyncMock(return_value=(MODEL_DEFAULT, "success"))
        endpoint = SimpleNamespace(anchor_task=task)
        row = dict(provider="anchor", arm="generate")
        prompt, env = "read. Final answer: schema", {"GEMINI_API_KEY": "private"}
        with patch("native.extract", new_callable=AsyncMock, return_value="graded") as extract:
            answer = await strategy(None)(page, None, env, MODEL_DEFAULT, prompt, row, None, endpoint)
        self.assertEqual(answer, "graded")
        page.bring_to_front.assert_awaited_once()
        task.assert_awaited_once_with("read. " + STAY, MODEL_DEFAULT)
        extract.assert_awaited_once_with(page, None, env, MODEL_DEFAULT, prompt, row)
        self.assertEqual(row["agent_model"], MODEL_DEFAULT)

    async def test_only_the_owned_blank_tab_is_closed_and_a_new_tab_invalidates_the_answer(self):
        page = prepared()
        blank = SimpleNamespace(url="about:blank", close=AsyncMock())
        page.context.pages.append(blank)
        blank.close.side_effect = lambda: page.context.pages.remove(blank)

        async def changed(*args):
            page.context.pages.append(SimpleNamespace(url="https://test.example/another"))
            return MODEL_DEFAULT, "success"

        with self.assertRaisesRegex(AbortStudy, "anchor_page"):
            await navigate(page, SimpleNamespace(anchor_task=changed), {}, "read", MODEL_DEFAULT)
        blank.close.assert_awaited_once()

    def test_merge_preserves_a_measured_first_run_and_absent_replay(self):
        job = dict(provider="anchor", task=344, round=1, prompt_hash="hash")
        rows = [dict(job, arm="generate", outcome="pass"),
                dict(job, arm="replay", outcome="not_measured", skipped=True)]
        data = summarize_host(report({}, rows)["native"]["anchor"])
        self.assertEqual(data["first"]["passed"], 1)
        self.assertIsNone(data["replay"]["passed"])
        self.assertIsNone(data["replay"]["model_calls"])
