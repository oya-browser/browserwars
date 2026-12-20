"""The same-script study: what the script does, how it is timed, and how its report and plan are judged."""

import argparse
import contextlib
import io
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, call, patch

from playwright.async_api import Error as PlaywrightError

import run
import script
from agent import AbortStudy
from constants import ARENA_DIGEST, HOSTED_ORIGIN, MS, ROUNDTRIP_SAMPLES
from evidence import _check_schedule
from output import show_script
from providers import Endpoint
from runner import _attempt
from study import exclusions, manifest
from workload import tasks

EXTERNAL = {"WEBARENA_URL": "https://arena.example.org", "WEBARENA_IMAGE": "test", "WEBARENA_ADMIN_LOGIN": "test"}


def page(count="351", broken=None):
    """A fake page that logs every call in order. `broken` is the step number whose element never appears."""
    log, fake = [], MagicMock()

    async def evaluate(_):
        log.append("evaluate")

    def locate(selector):
        number = [s for _, _, s in script.SCRIPTS[344]].index(selector) + 1

        async def act(**_):
            log.append(f"step {number}")
            if number == broken:
                raise PlaywrightError("Timeout 10000ms exceeded")
            return count

        found = MagicMock()
        found.first.click = act
        found.first.inner_text = act
        return found

    fake.evaluate = evaluate
    fake.locator = locate
    return fake, log


def row(provider, rnd, outcome="pass", **fields):
    base = dict(provider=provider, task=344, round=rnd, outcome=outcome, cleanup_failed=False,
                usd=dict(subtotal=0.0001, total=0.0001, bill_ms=1000))
    return {**base, "handover_ms": 1000, "ready_ms": 2000, "script_ms": 500, "roundtrip_ms": 40, **fields}


class ScriptTest(unittest.IsolatedAsyncioTestCase):
    async def drive(self, fake):
        record = dict(task=344)
        answer = await script.drive(fake, None, {}, None, "", record, "")
        return answer, record

    async def test_the_script_reads_the_count_as_a_retrieve_answer(self):
        answer, record = await self.drive(page()[0])
        self.assertEqual(answer, {"task_type": "RETRIEVE", "status": "SUCCESS", "retrieved_data": [351]})
        self.assertIn("script_ms", record)

    async def test_the_round_trip_is_sampled_before_the_script_clock_starts(self):
        fake, log = page()
        _, record = await self.drive(fake)
        self.assertEqual(log[:ROUNDTRIP_SAMPLES], ["evaluate"] * ROUNDTRIP_SAMPLES)
        self.assertNotIn("evaluate", log[ROUNDTRIP_SAMPLES:])
        self.assertIsInstance(record["roundtrip_ms"], int)

    async def test_the_script_never_sleeps(self):
        with patch("asyncio.sleep", side_effect=AssertionError("fixed pause")):
            await self.drive(page()[0])

    async def test_round_trip_preserves_fractional_durations_and_rounds_only_the_median(self):
        fake, _ = page()
        fake.evaluate = AsyncMock(return_value=0)
        durations = [1.25, 1.875] * (ROUNDTRIP_SAMPLES // 2)
        ticks = [t for duration in durations for t in (0, duration / MS)]
        with patch("script.perf_counter", side_effect=[*ticks, 0, 1]):
            _, record = await self.drive(fake)
        self.assertEqual(fake.evaluate.await_args_list, [call("0")] * ROUNDTRIP_SAMPLES)
        self.assertEqual(record["roundtrip_samples_ms"], durations)
        self.assertEqual(record["roundtrip_ms"], 2)
        self.assertEqual(record["script_ms"], MS)

    async def test_interrupted_sampling_keeps_finished_calls_without_a_partial_score(self):
        fake, log = page()
        fake.evaluate = AsyncMock(side_effect=[0, PlaywrightError("disconnected")])
        record = dict(task=344)
        with patch("script.perf_counter", side_effect=[0, 0.125, 1]), self.assertRaises(PlaywrightError):
            await script.drive(fake, None, {}, None, "", record, "")
        self.assertEqual(record["roundtrip_samples_ms"], [125])
        self.assertNotIn("roundtrip_ms", record)
        self.assertNotIn("script_ms", record)
        self.assertEqual(log, [])

    async def test_a_step_that_cannot_act_records_its_number_and_fails_the_attempt(self):
        fake, log = page(broken=2)
        with self.assertRaisesRegex(AbortStudy, "step_failed"):
            await self.drive(fake)
        record = dict(task=344)
        with self.assertRaises(AbortStudy):
            await script.drive(page(broken=2)[0], None, {}, None, "", record, "")
        self.assertEqual((record["failed_step"], record["total_steps"]), (2, 3))
        self.assertEqual(record["failed_reason"], "element not found in time")
        self.assertNotIn("step 3", log)
        self.assertIn("script_ms", record)

    async def test_a_count_that_is_not_a_number_fails_the_last_step(self):
        record = dict(task=344)
        with self.assertRaisesRegex(AbortStudy, "step_failed"):
            await script.drive(page(count="351 records")[0], None, {}, None, "", record, "")
        self.assertEqual((record["failed_step"], record["failed_reason"]), (3, "count is not a number"))


class AttemptTest(unittest.IsolatedAsyncioTestCase):
    async def attempt(self, study, calls=0):
        async def strategy(page, http, env, model, prompt, record, first, endpoint):
            record["calls"] = calls
            return {"task_type": "RETRIEVE", "status": "SUCCESS", "retrieved_data": [351]}

        fake = MagicMock()
        fake.chromium.connect_over_cdp = AsyncMock(return_value=MagicMock(version="123.4", close=AsyncMock()))
        with (
            patch("runner.session") as session,
            patch("runner.prepare", new_callable=AsyncMock),
            patch("runner.observe", AsyncMock(return_value="page")),
            patch("runner.grade", return_value="pass"),
        ):
            session.return_value.__aenter__.return_value = Endpoint("wss://example.test")
            return await _attempt(dict(provider="steel", task=344, round=1), fake, None, EXTERNAL,
                                  {"model": None, "study": study}, "prompt", None, strategy)

    async def test_handed_over_plus_first_page_equals_startup(self):
        record = await self.attempt("script")
        self.assertEqual(record["handover_ms"] + record["ready_ms"], record["startup_ms"])

    async def test_zero_model_calls_keep_usage_complete_only_in_the_script_study(self):
        self.assertTrue((await self.attempt("script"))["usage_complete"])
        self.assertFalse((await self.attempt("baseline"))["usage_complete"])


class ReportTest(unittest.TestCase):
    plan = dict(providers=["oya", "steel"], rounds=2, rates=dict(as_of="2026-12-13"), study="script")

    def test_private_durations_do_not_change_public_scores_or_error_reports(self):
        rows = [row("oya", 1), row("steel", 1), row("oya", 2, "solver_error")]
        expected = script.report(self.plan, rows)
        for attempt in rows:
            attempt["roundtrip_samples_ms"] = [40.25] * ROUNDTRIP_SAMPLES
        self.assertEqual(script.report(self.plan, rows), expected)

    def test_medians_use_only_rounds_every_host_passed(self):
        rows = [row("oya", 1), row("steel", 1), row("oya", 2, script_ms=99_000), row("steel", 2, "step_failed")]
        report = script.report(self.plan, rows)
        self.assertEqual(report["shared_rounds"], 1)
        self.assertEqual(report["providers"]["oya"]["script_ms"], 500)
        self.assertEqual(report["providers"]["oya"]["passed"], 2)
        self.assertEqual(report["errors"][0]["outcome"], "step_failed")

    def test_no_shared_round_gives_no_medians(self):
        report = script.report(self.plan, [row("oya", 1), row("steel", 1, "fail")])
        self.assertEqual(report["shared_rounds"], 0)
        self.assertIsNone(report["providers"]["oya"]["script_ms"])

    def test_an_unpriced_bandwidth_meter_marks_the_cost_partial(self):
        rows = [row("oya", 1), row("steel", 1, usd=dict(subtotal=0.001, total=None, bill_ms=60000))]
        report = script.report(self.plan, rows)
        self.assertTrue(report["providers"]["steel"]["partial"])
        self.assertFalse(report["providers"]["oya"]["partial"])


class ExclusionTest(unittest.TestCase):
    def rows(self, **fields):
        return [dict(row(p, 1), usage_complete=True, browser_build="1", start_hash="h", **fields) for p in ("oya", "steel")]

    def plan(self, study):
        return dict(study=study, region_status="operator-declared",
                    schedule=[dict(provider=p, round=1, task=344) for p in ("oya", "steel")])

    def test_a_script_report_ignores_the_missing_model_version(self):
        self.assertEqual(exclusions(self.plan("script"), self.rows()), [])

    def test_the_baseline_still_flags_a_missing_model_version(self):
        self.assertIn("missing or different model_version", exclusions(self.plan("baseline"), self.rows()))

    def test_different_browser_builds_mark_a_script_report_diagnostic(self):
        rows = self.rows()
        rows[1]["browser_build"] = "2"
        self.assertIn("missing or different browser_build", exclusions(self.plan("script"), rows))


class PlanTest(unittest.TestCase):
    def plan(self, env=None, providers=("oya", "browser-use", "browserbase", "steel", "kernel"), task=344):
        args = argparse.Namespace(providers=list(providers), tasks=[task], rounds=5, seed=42, study="script")
        cases, dataset = tasks()
        return manifest(args, {"WEBARENA_MODE": "hosted", "WEBARENA_URL": HOSTED_ORIGIN,
                               "WEBARENA_IMAGE": ARENA_DIGEST, **(env or {})}, cases, dataset)

    def test_the_default_plan_is_25_sessions_and_no_model_calls(self):
        plan = self.plan()
        self.assertEqual((len(plan["schedule"]), plan["max_calls"], plan["model"]), (25, 0, None))

    def test_the_runner_region_is_stored_in_plain_text(self):
        self.assertEqual(self.plan({"BENCH_RUNNER_REGION": "us-east"})["runner_region"], "us-east")

    def test_an_invalid_runner_region_is_refused(self):
        with self.assertRaisesRegex(ValueError, "runner region"):
            self.plan({"BENCH_RUNNER_REGION": "US East!"})

    def test_verify_accepts_a_one_host_script_plan(self):
        plan = self.plan(providers=("steel",))
        _check_schedule(plan, tasks()[0])

    def test_verify_rejects_a_script_plan_for_a_task_without_a_script(self):
        plan = self.plan(providers=("steel",), task=41)
        with self.assertRaisesRegex(ValueError, "task set"):
            _check_schedule(plan, tasks()[0])


class OutputTest(unittest.TestCase):
    """What a reader sees: rows in the order given, plain notes for each failure, and the diagnostic warning."""

    def shown(self, rows, flags=()):
        plan = dict(providers=["oya", "steel"], rounds=2, study="script", runner_region="us-east",
                    rates=dict(as_of="2026-12-13", hosting={p: dict(plan="p", usd_per_hour="0.1", ceil_ms=1)
                                                             for p in ("oya", "steel")}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            show_script(dict(script.report(plan, rows), exclusions=list(flags)))
        return out.getvalue()

    def test_rows_keep_the_order_given_and_never_rank(self):
        text = self.shown([row("oya", 1, script_ms=900), row("steel", 1, script_ms=100)])
        lines = [l.split()[0] for l in text.splitlines() if l.startswith(("oya ", "steel "))]
        self.assertEqual(lines, ["oya", "steel"])
        self.assertNotRegex(text.lower(), "fastest|cheapest|winner")

    def test_each_failure_gets_a_plain_note(self):
        text = self.shown([
            row("oya", 1), row("steel", 1, "step_failed", phase="solve", failed_step=2, total_steps=3,
                failed_reason="element not found in time"),
            row("oya", 2, "startup_error", phase="startup"), row("steel", 2, "fail", phase="grade"),
        ])
        self.assertIn("steel round 1 script stopped at step 2 of 3: element not found in time", text)
        self.assertIn("oya round 2 did not start: startup_error", text)
        self.assertIn("steel round 2 wrong answer", text)

    def test_a_pass_with_a_failed_release_says_so(self):
        text = self.shown([row("oya", 1, cleanup_failed=True, phase="grade"), row("steel", 1)])
        self.assertIn("oya round 1 pass, but the browser was not released cleanly", text)

    def test_a_diagnostic_report_warns_against_quoting_it(self):
        self.assertIn("Do not quote these figures", self.shown([row("oya", 1), row("steel", 1)], ["x"]))


class RefusalTest(unittest.TestCase):
    def test_tasks_without_a_script_are_refused_before_settings_are_read(self):
        for flags in (["--tasks", "41"], ["--expanded"], ["--all"]):
            with (
                patch.object(sys, "argv", ["run.py", "--study", "script", *flags]),
                patch("run.read_settings", side_effect=AssertionError("settings read")),
                self.assertRaisesRegex(SystemExit, "No checked-in script"),
            ):
                run.main()


if __name__ == "__main__":
    unittest.main()
