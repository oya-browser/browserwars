"""The native study counts a replay only when the vendor's own artifact ran without a model."""

import asyncio
import contextlib
import json
import tempfile
import io
import unittest
from http import HTTPStatus
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

import native
from agent import AbortStudy
from journal import Journal
from output import show_native

PLAN = dict(prompts={"344": "hash"})


def job(provider, arm):
    return dict(provider=provider, task=344, round=1, arm=arm, prompt_hash="hash")


def attempts(outcomes):
    """A fake attempt: one finished row per call, with the given outcomes in order."""
    left = list(outcomes)

    async def attempt(job, *args):
        return dict(job, outcome=left.pop(0), cleanup_failed=False, completion_ms=1000, prompt_hash="hash")

    return attempt


async def run(provider, outcomes, saved=True):
    jobs = [job(provider, arm) for arm in ("generate", "replay")]
    with patch("native.readiness", return_value="Ready"), patch.object(native.NativeArtifact, "saved", saved):
        return await native.block(jobs, attempts(outcomes), None, None, {}, PLAN, "prompt", None)


class ReplayTest(unittest.IsolatedAsyncioTestCase):
    """A replay is model-free only when that was measured."""

    def artifact(self, calls, counted):
        made = native.NativeArtifact()
        made.name = "browserbase"
        made._bridge_replay = AsyncMock(return_value=(calls, counted))
        return made

    async def test_a_replay_with_no_model_call_completes_and_reports_its_tokens(self):
        row = {}
        await self.artifact(0, dict(input=0, output=0)).replay(None, None, row)
        self.assertEqual(row, dict(replay="completed", replay_model_calls=0, replay_input=0, replay_output=0))

    async def test_a_model_call_during_replay_fails_the_row(self):
        row = {}
        with self.assertRaisesRegex(AbortStudy, "replay_used_model"):
            await self.artifact(2, dict(input=900, output=10)).replay(None, None, row)
        self.assertEqual((row["replay"], row["replay_input"]), ("attempted", 900))

    async def test_an_unmeasured_count_is_neither_a_pass_nor_zero(self):
        row = {}
        with self.assertRaisesRegex(AbortStudy, "replay_unmeasured"):
            await self.artifact(None, {}).replay(None, None, row)
        self.assertIsNone(row["replay_model_calls"])
        self.assertIsNone(row["replay_input"])

    async def test_stagehand_cannot_infer_zero_calls_from_missing_or_conflicting_usage(self):
        for tokens in ({}, {"input": 0}, {"input": False, "output": 0}, {"input": 0, "output": 2}):
            row = {}
            with self.subTest(tokens=tokens), self.assertRaisesRegex(AbortStudy, "replay_unmeasured"):
                await self.artifact(0, tokens).replay(None, None, row)
            self.assertIsNone(row["replay_model_calls"])

    async def test_oya_counts_only_its_own_calls_that_reach_a_model(self):
        made = native.NativeArtifact()
        made.name, made.key, made.count = "oya", "bw-1", 2
        endpoint = SimpleNamespace(oya_session=None, oya_calls=["/api/browsers/start"])

        async def submit(session, page, name, count, row):
            endpoint.oya_calls += ["/api/playbooks/bw-1", "/api/browsers/b/playbooks/bw-1/recover"]

        with patch("native.submit", submit), self.assertRaisesRegex(AbortStudy, "replay_used_model"):
            await made.replay(None, endpoint, {})

    async def test_chat_is_a_model_call_even_if_no_tokens_are_reported(self):
        made = native.NativeArtifact()
        made.name, made.key, made.count = "oya", "bw-1", 2
        endpoint = SimpleNamespace(oya_session=None, oya_calls=[])

        async def submit(*args):
            endpoint.oya_calls.append("/api/browsers/b/chat")

        with patch("native.submit", submit), self.assertRaisesRegex(AbortStudy, "replay_used_model"):
            await made.replay(None, endpoint, {})


class OyaGenerateTest(unittest.IsolatedAsyncioTestCase):
    """Oya's first-run tokens come from the SDK when it reports them, and stay unmeasured when not."""

    async def test_owned_browser_skips_metadata_get_and_deletes_the_generated_playbook(self):
        requests = []

        async def reply(transport, request):
            requests.append(request)
            body = dict(steps=5, text="done", usage=dict(input=90, output=4))
            return httpx.Response(200, json=body, request=request)

        endpoint = SimpleNamespace(oya_session=SimpleNamespace(id="b1", provider="oya-cloud", reused=False))
        row = dict(provider="oya")
        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", reply):
            async with native.NativeArtifact() as made:
                await made.generate(None, endpoint, row, dict(GEMINI_API_KEY="model-test", OYA_API_KEY="test"), "t", "m")
        self.assertEqual([(r.method, r.url.path) for r in requests], [
            ("POST", "/api/browsers/b1/chat"), ("POST", "/api/browsers/b1/playbooks"),
            ("DELETE", "/api/playbooks/" + made.key),
        ])
        self.assertEqual(requests[0].headers["X-Oya-Llm-Api-Key"], "model-test")
        self.assertEqual(requests[0].headers["X-Oya-Llm-Provider"], "gemini")
        self.assertEqual(requests[0].headers["X-Oya-Llm-Model"], "m")
        self.assertEqual((row["generate_input"], row["generate_output"]), (90, 4))

    async def test_rejected_playbook_still_releases_the_artifact(self):
        client = MagicMock(playbooks=SimpleNamespace(remove=AsyncMock()))
        client.__aenter__.return_value = client
        endpoint = SimpleNamespace(oya_session=SimpleNamespace(id="b1", provider="oya-cloud", reused=False))
        session = SimpleNamespace(ask=AsyncMock(), to_playbook=AsyncMock(return_value={"steps": 0}))
        with patch("native.oya_browser.AsyncOya", return_value=client), patch("native.oya_browser.AsyncBrowser", return_value=session):
            with self.assertRaisesRegex(AbortStudy, "generation_failed"):
                async with native.NativeArtifact() as made:
                    await made.generate(None, endpoint, dict(provider="oya"), dict(GEMINI_API_KEY="k", OYA_API_KEY="o"), "t", "m")
        client.playbooks.remove.assert_awaited_once_with(made.key)
        self.assertFalse(made.saved)

    async def generate(self, usage):
        session = SimpleNamespace(ask=AsyncMock(), to_playbook=AsyncMock(return_value={"steps": 5}), last_usage=usage)
        client = MagicMock(browser=SimpleNamespace(get=AsyncMock(return_value=session)),
                           playbooks=SimpleNamespace(remove=AsyncMock()))
        client.__aenter__.return_value = client
        made, row = native.NativeArtifact(), dict(provider="oya")
        endpoint = SimpleNamespace(oya_session=SimpleNamespace(id="b1", provider="local"))
        with patch("native.oya_browser.AsyncOya", return_value=client):
            async with made:
                await made.generate(None, endpoint, row, dict(GEMINI_API_KEY="k", OYA_API_KEY="o"), "t", "m")
        return row

    async def test_the_tokens_oya_reports_for_the_first_run_are_recorded(self):
        row = await self.generate(dict(input=900, output=40))
        self.assertEqual((row["generate_input"], row["generate_output"], row["action_count"]), (900, 40, 5))

    async def test_an_sdk_that_reports_no_tokens_leaves_them_unmeasured(self):
        row = await self.generate(None)
        self.assertEqual((row["generate_input"], row["generate_output"]), (None, None))


class BlockTest(unittest.IsolatedAsyncioTestCase):
    """Generation then replay, each counted once and never retried."""

    async def test_a_generated_artifact_is_replayed_on_a_second_session(self):
        rows, stop = await run("oya", ["pass", "pass"])
        self.assertEqual([r.get("artifact") for r in rows], ["saved", None])
        self.assertFalse(stop)

    async def test_a_failed_generation_is_a_counted_failure_and_its_replay_does_not_run(self):
        rows, _ = await run("oya", ["generation_failed"], saved=False)
        self.assertEqual(rows[0]["artifact"], "generation_failed")
        self.assertEqual((rows[1]["outcome"], rows[1]["skipped"]), ("no_artifact", True))

    async def test_a_wrong_answer_after_generating_saves_nothing_to_replay(self):
        rows, _ = await run("oya", ["fail"])
        self.assertEqual(rows[1]["outcome"], "no_artifact")

    async def test_a_host_without_the_feature_starts_no_session(self):
        rows, stop = await run("steel", [])
        self.assertEqual([r["outcome"] for r in rows], ["not_offered", "not_offered"])
        self.assertFalse(stop)

    async def test_anchor_uses_one_session_and_leaves_replay_unmeasured(self):
        rows, stop = await run("anchor", ["pass"])
        self.assertEqual([r["outcome"] for r in rows], ["pass", "not_measured"])
        self.assertNotIn("artifact", rows[0])
        self.assertTrue(rows[1]["skipped"])
        self.assertIsNone(native.report({}, rows)["native"]["anchor"]["replayed"])
        self.assertFalse(stop)

    async def test_unexpected_model_or_lost_session_stops_billable_work(self):
        for outcome in ("anchor_http_403", "anchor_page", "anchor_model", "anchor_session", "setup_error"):
            rows, stop = await run("anchor", [outcome])
            self.assertTrue(stop)
            self.assertTrue(native.report({}, rows)["exclusions"])

    async def test_anchor_cleanup_failure_stops_work_and_records_the_skipped_replay(self):
        jobs = [job("anchor", arm) for arm in ("generate", "replay")]
        attempt = AsyncMock(return_value=dict(jobs[0], outcome="pass", cleanup_failed=True, prompt_hash="hash"))
        rows, stop = await native.block(jobs, attempt, None, None, {}, PLAN, "prompt", None)
        self.assertTrue(stop)
        self.assertTrue(native.report({}, rows)["exclusions"])
        self.assertEqual(rows[1]["outcome"], "not_measured")
        attempt.assert_awaited_once()

    async def test_unconfirmed_release_leaves_an_explicit_skip_and_invalidates_the_report(self):
        jobs = [job("oya", arm) for arm in ("generate", "replay")]
        attempt = AsyncMock(return_value=dict(jobs[0], outcome="pass", cleanup_failed=True, prompt_hash="hash"))
        with patch("native.readiness", return_value="Ready"):
            rows, stop = await native.block(jobs, attempt, None, None, {}, PLAN, "prompt", None)
        self.assertTrue(stop)
        self.assertTrue(rows[1]["skipped"])
        self.assertTrue(native.report({}, rows)["exclusions"])
        attempt.assert_awaited_once()


class PlaybookCleanupTest(unittest.IsolatedAsyncioTestCase):
    """Only a confirmed deletion or absent artifact allows another billable block."""

    async def test_missing_playbook_is_already_clean(self):
        absent = native.oya_browser.OyaError("absent", HTTPStatus.NOT_FOUND)
        await native._forget(SimpleNamespace(remove=AsyncMock(side_effect=absent)), "synthetic")

    async def test_interrupted_generation_warns_without_masking_cancellation_or_inventing_a_row(self):
        artifact, log, checkpoint = native.NativeArtifact(), io.StringIO(), MagicMock()
        failure = native.oya_browser.OyaError("private", HTTPStatus.SERVICE_UNAVAILABLE)

        async def cancel(*args):
            artifact.push_async_callback(native._forget, SimpleNamespace(remove=AsyncMock(side_effect=failure)), "key")
            raise asyncio.CancelledError

        with patch("native.NativeArtifact", return_value=artifact), patch("native.readiness", return_value="Ready"), \
             contextlib.redirect_stderr(log), self.assertRaises(asyncio.CancelledError):
            await native.block([job("oya", "generate")], cancel, None, None, {}, PLAN, "prompt", None, checkpoint=checkpoint)
        self.assertIn("cleanup unconfirmed", log.getvalue())
        self.assertNotIn("private", log.getvalue())
        checkpoint.assert_not_called()

    async def test_failed_deletion_marks_the_final_checkpoint_and_stops_paid_work(self):
        failure = native.oya_browser.OyaError("unavailable", HTTPStatus.SERVICE_UNAVAILABLE)
        artifact = native.NativeArtifact()
        artifact.saved = True
        artifact.push_async_callback(native._forget, SimpleNamespace(remove=AsyncMock(side_effect=failure)), "synthetic")
        jobs = [job("oya", arm) for arm in ("generate", "replay")]
        plan = dict(PLAN, plan_hash="hash", day="2026-12-15")
        with tempfile.TemporaryDirectory() as scratch, patch("native.NativeArtifact", return_value=artifact), \
             patch("native.readiness", return_value="Ready"), patch("journal.charge", return_value={}):
            journal = Journal(Path(scratch), plan)
            rows, stop = await native.block(jobs, attempts(["pass", "pass"]), None, None, {}, plan, "prompt", None,
                                            checkpoint=journal.checkpoint)
            final = json.loads(journal.pending.read_text())
            self.assertTrue(final["finalized"])
            self.assertTrue(final["attempts"][0]["cleanup_failed"])
            self.assertTrue(journal.commit(rows)[0]["cleanup_failed"])
            self.assertTrue(stop)


class BridgeTest(unittest.TestCase):
    """A vendor runner's output may carry page text. Only known counters cross into the evidence."""

    def test_only_whitelisted_non_negative_integers_are_kept(self):
        line = '{"calls": 0, "input": 12, "output": "secret", "steps": -1, "url": "https://private", "extra": 3}'
        self.assertEqual(native._counters(line), dict(calls=0, input=12))

    def test_output_that_is_not_an_object_is_refused(self):
        for line in ("not json", "[1]"):
            with self.assertRaisesRegex(AbortStudy, "bridge_output"):
                native._counters(line)


class OutputTest(unittest.TestCase):
    """What a reader sees per host: the first run, what it was converted to, and the second run."""

    def shown(self, rows):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            show_native(native.report({}, rows))
        return out.getvalue()

    def line(self, text, host):
        return next(l.split() for l in text.splitlines() if l.startswith(host + " "))

    def test_each_run_shows_its_result_time_and_tokens_and_never_the_word_free(self):
        made = dict(job("oya", "generate"), outcome="pass", artifact="saved", completion_ms=71221,
                    generate_input=None, generate_output=None)
        played = dict(job("oya", "replay"), outcome="pass", replay="completed", completion_ms=6264, phase="grade",
                      replay_model_calls=0, replay_input=0, replay_output=0)
        text = self.shown([made, played])
        self.assertEqual(self.line(text, "oya"), ["oya", "generated", "Playwright", "pass", "71.2", "s",
                                                  "Unmeasured+Unmeasured", "pass", "6.3", "s", "0+0", "0"])
        self.assertIn("oya 2nd run success 1 / 1", text)
        self.assertNotIn("free", text.lower())

    def test_n_plus_one_matches_rounds_and_excludes_failed_first_runs_even_if_interleaved(self):
        made = dict(job("oya", "generate"), outcome="pass", artifact="saved")
        replay = dict(job("oya", "replay"), phase="grade", outcome="pass", replay="completed", replay_model_calls=0)
        rows = [made, dict(made, round=2, outcome="fail"), dict(replay, round=2, outcome="no_artifact", skipped=True),
                replay, dict(made, round=3), dict(replay, round=3, replay_model_calls=1)]
        self.assertIn("oya 2nd run success 1 / 2 (50%)", self.shown(rows))

    def test_partial_duplicate_or_mismatched_replays_cannot_supply_a_denominator(self):
        first = dict(job("oya", "generate"), outcome="pass", artifact="saved")
        replay = dict(job("oya", "replay"), outcome="fail")
        for rows in ([first], [replay], [first, replay, replay], [first, dict(replay, task=345)],
                     [first, dict(replay, provider="browserbase")], [first, dict(replay, round=2)],
                     [first, dict(replay, prompt_hash="different")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                native.report({}, rows)

    def test_missing_or_unplanned_prompts_cannot_supply_a_passing_pair(self):
        first = dict(job("oya", "generate"), outcome="pass", artifact="saved")
        replay = dict(job("oya", "replay"), phase="grade", outcome="pass", replay="completed", replay_model_calls=0)
        for row in (first, replay):
            del row["prompt_hash"]
        for plan, values in (({}, {}), (PLAN, {}), ({}, {"prompt_hash": ""}), (PLAN, {"prompt_hash": "other"})):
            with self.subTest(plan=plan, values=values), self.assertRaisesRegex(ValueError, "prompt"):
                native.report(plan, [dict(first, **values), dict(replay, **values)])

    def test_replay_midpoints_round_up_to_match_the_site(self):
        rows = []
        for turn in range(1, 17):
            rows.append(dict(job("oya", "generate"), round=turn, outcome="pass", artifact="saved"))
            rows.append(dict(job("oya", "replay"), round=turn, phase="grade", replay="completed",
                             replay_model_calls=0, outcome="pass" if turn == 1 else "fail"))
        self.assertIn("1 / 16 (6.3%)", self.shown(rows))

    def test_archived_cache_hits_need_confirmed_zero_tokens_and_no_fallback(self):
        made = dict(job("browserbase", "generate"), outcome="pass", artifact="saved")
        replay = dict(job("browserbase", "replay"), phase="grade", outcome="pass", replay="completed",
                      replay_model_calls=0, replay_input=0, replay_output=0)
        self.assertIn("1 / 1 (100%)", self.shown([made, replay]))
        for change in (dict(replay_input=None), dict(replay_output=2), dict(fallback=True)):
            with self.subTest(change=change):
                self.assertIn("0 / 1 (0%)", self.shown([made, dict(replay, **change)]))

    def test_no_first_passes_produce_no_replay_percentage(self):
        first = dict(job("oya", "generate"), outcome="fail")
        replay = dict(job("oya", "replay"), outcome="no_artifact", skipped=True)
        text = self.shown([first, replay])
        self.assertIn("No first-run passes", text)
        self.assertNotIn("2nd run success", text)

    def test_an_unmeasured_count_is_printed_as_unmeasured_with_the_reason_for_the_failure(self):
        made = dict(job("browser-use", "generate"), outcome="pass", artifact="saved", completion_ms=1000,
                    generate_input=500, generate_output=20)
        played = dict(job("browser-use", "replay"), outcome="replay_unmeasured", replay="attempted",
                      completion_ms=2000, replay_model_calls=None, replay_input=None, replay_output=None)
        text = self.shown([made, played])
        self.assertEqual(self.line(text, "browser-use")[3:], ["pass", "1.0", "s", "500+20", "fail", "2.0", "s",
                                                              "Unmeasured+Unmeasured", "Unmeasured"])
        self.assertIn("browser-use 2nd run failed: replay_unmeasured", text)
        self.assertIn("browser-use 2nd run success 0 / 1", text)

    def test_a_failed_first_run_leaves_the_second_run_columns_empty(self):
        made = dict(job("oya", "generate"), outcome="generation_failed", artifact="generation_failed",
                    completion_ms=5000)
        played = dict(job("oya", "replay"), outcome="no_artifact", skipped=True)
        text = self.shown([made, played])
        self.assertEqual(self.line(text, "oya")[3:], ["fail", "5.0", "s", "Unmeasured+Unmeasured", "not-run", "-",
                                                      "-", "-"])
        self.assertIn("oya 1st run failed: generation_failed", text)

    def test_a_host_without_the_feature_carries_no_numbers(self):
        rows = [dict(job("steel", arm), outcome="not_offered", skipped=True) for arm in ("generate", "replay")]
        text = self.shown(rows)
        self.assertEqual(self.line(text, "steel"), ["steel", "not", "offered", *["-"] * 7])
        self.assertIn("steel: no replay. Exports an agent trace only (vendor docs read 2026-12-13)", text)
        self.assertNotIn("steel 2nd run success", text)

    def test_anchor_shows_first_run_but_never_counts_an_unmeasured_replay_as_zero(self):
        rows = [dict(job("anchor", "generate"), outcome="pass", completion_ms=1000),
                dict(job("anchor", "replay"), outcome="not_measured", skipped=True)]
        text = self.shown(rows)
        self.assertIn("pass", self.line(text, "anchor"))
        self.assertIn("anchor: replay not measured", text)
        self.assertNotIn("anchor 2nd run success", text)
