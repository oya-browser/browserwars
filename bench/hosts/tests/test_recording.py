"""A successful replay must still answer the live question within the same budget."""

import unittest
from unittest.mock import AsyncMock, patch

from recording import Capture, strategy


class RecordingTest(unittest.IsolatedAsyncioTestCase):
    """Control observations are never an answer cache."""

    async def test_extract_uses_live_observation_and_fresh_history(self):
        drive = strategy(None, AsyncMock())
        row = dict(arm="optimized", input=0, output=0, usage_complete=True, steps=[])
        reply = '{"task_type":"RETRIEVE","retrieved_data":[2]}'
        with (
            patch("recording.observe", AsyncMock(return_value="fresh")),
            patch("recording.generate", AsyncMock(return_value=reply)) as generate,
        ):
            result = await drive(None, None, {}, "model", "prompt", row, "stale", None)
        request = generate.await_args.args[3]
        self.assertIn("fresh", str(request))
        self.assertNotIn("stale", str(request))
        self.assertEqual(result["retrieved_data"], [2])

    async def test_ambiguous_handle_unsavable(self):
        element = AsyncMock()
        element.evaluate.side_effect = [dict(tag="a", text="Reviews"), False]
        self.assertIsNone(await Capture().inspect(element, dict(name="Reviews"), ""))

    async def test_session_values_unsavable(self):
        element = AsyncMock()
        element.evaluate.return_value = dict(tag="a", text="Reviews")
        self.assertIsNone(await Capture().inspect(element, dict(name="Reviews"), "/key/secret"))

    async def test_malformed_extraction_is_distinct_from_call_budget(self):
        from agent import AbortStudy
        from recording import extract

        row = dict(input=0, output=0, usage_complete=True, steps=[])
        with (
            patch("recording.observe", AsyncMock(return_value="fresh")),
            patch("recording.generate", AsyncMock(return_value="{}")),
        ):
            with self.assertRaisesRegex(AbortStudy, "extraction_failed"):
                await extract(None, None, {}, "model", "prompt", row)

    async def test_preserves_verified_menu_parent_but_discards_unrelated_attributes(self):
        element = AsyncMock()
        element.evaluate.side_effect = [
            dict(tag="a", text="Reviews", parentId="menu-reviews", parentUi="unrelated"),
            True,
        ]
        action = await Capture().inspect(element, dict(action="click", name="Reviews", role="link"), "")
        self.assertEqual(action["el"], dict(tag="a", text="Reviews", parentId="menu-reviews"))
