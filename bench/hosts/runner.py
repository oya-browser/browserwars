"""Serial, bounded remote sessions with per-attempt evidence, even when a provider fails."""

import asyncio
import json
import re
import sys
from datetime import datetime, timezone
from time import perf_counter

import httpx
from playwright.async_api import async_playwright

from agent import AbortStudy, ViewportMismatch, observe, prepare, solve
from constants import (
    ARMS,
    MS,
    NATIVE_ARMS,
    NATIVE_FIRST_ONLY,
    RELEASE_TIMEOUT,
    REQUEST_TIMEOUT,
    ROOT,
    STARTUP_TIMEOUT,
    TIMEOUT,
    VIEWPORT,
)
from docker_site import SetupError
from fixture import trial_site
from hosted import HostedAccess
from journal import Journal
from relay import Relay
from providers import session
from study import VALID, origin_of, summarize
from native import block as native_block
import script
from trials import block
from workload import digest, evaluator, grade


def _ms(start):
    return round((perf_counter() - start) * MS)


async def _drive(pw, http, env, plan, prompt, record, endpoint, started, startup, relay, strategy=None):
    """Browser launch and login count toward startup. The first agent observation starts the clock."""
    active = perf_counter()
    events = []
    browser = await pw.chromium.connect_over_cdp(
        endpoint.url, headers=endpoint.headers, timeout=STARTUP_TIMEOUT * MS
    )
    # Handed over ends at a working CDP connection, not at an address the SDK returned early.
    record["handover_ms"] = _ms(started)
    try:
        record["cdp_ms"] = _ms(active)
        record.update(endpoint.startup_parts)
        if not re.fullmatch(r"[0-9.]{1,48}", browser.version):
            raise AbortStudy("unknown_browser_version")
        record["browser_build"] = browser.version
        record["readiness_ms"] = {}
        try:
            page = await prepare(browser, env, events, relay, phases=record["readiness_ms"])
        finally:
            if isinstance(relay, Relay):
                record["setup_relay"] = relay.snapshot()
        if isinstance(relay, HostedAccess):
            record["direct_dashboard"] = True
        startup.reschedule(None)
        record["startup_ms"] = _ms(started)
        record["ready_ms"] = record["startup_ms"] - record["handover_ms"]
        record["phase"] = "solve"
        task_start = perf_counter()
        try:
            async with asyncio.timeout(TIMEOUT) as budget:
                first = await observe(page, env.get("WEBARENA_URL"))
                record["start_hash"] = digest(first)
                args = page, http, env, plan["model"], prompt, record, first
                answer = await strategy(*args, endpoint) if strategy else await solve(*args)
        except TimeoutError:
            if not budget.expired():
                raise AbortStudy("solver_error") from None
            raise
        finally:
            record["completion_ms"] = _ms(task_start)
        return answer, events
    finally:
        try:
            async with asyncio.timeout(RELEASE_TIMEOUT):
                await browser.close()
                record["active_ms"] = _ms(active)
        except asyncio.CancelledError:
            record["cleanup_failed"] = True
            raise
        except Exception:
            record["cleanup_failed"] = True


def _save_cancelled_attempt(checkpoint, record, prompt, started):
    """Save paid first runs and partial command timings after release, outside the scored journal."""
    anchor = (record["provider"] in NATIVE_FIRST_ONLY and record.get("arm") in NATIVE_ARMS
              and record["phase"] != "fixture")
    if checkpoint is None or not (anchor or record.get("roundtrip_samples_ms")):
        return
    try:
        row = dict(record, outcome="cancelled", prompt_hash=digest(prompt), elapsed_ms=_ms(started))
        if anchor:
            row.update(usage_complete=False, input=None, output=None)
        checkpoint([row], finalized=False)
    except Exception:
        print("Could not save the interrupted attempt.", file=sys.stderr)


def _grade(record, judge, answer, events):
    record["phase"] = "grade"
    record["answer_hash"] = digest(answer)
    record["outcome"] = grade(judge, record["task"], answer, events) if answer else "call_limit"


def _check_fixture(record, relay):
    """Invalidate a lost fixture before submitting a recording and after all release paths."""
    if relay and relay.failed:
        record["outcome"] = "hosted_site_error" if isinstance(relay, HostedAccess) else "relay_error"


async def _attempt(job, pw, http, env, plan, prompt, judge, strategy=None, *, checkpoint=None, demonstration=None):
    record = dict(
        job,
        phase="fixture",
        calls=0,
        model_ms=0,
        input=0,
        output=0,
        steps=[],
        usage_complete=True,
        pending=False,
        cleanup_failed=False,
        startup_ms=None,
        completion_ms=None,
    )
    started = perf_counter()
    relay = None
    try:
        async with trial_site(http, env, record) as relay:
            record["fixture_ms"] = _ms(started)
            started = perf_counter()
            record["phase"] = "startup"
            endpoint = None
            try:
                async with asyncio.timeout(STARTUP_TIMEOUT) as startup:
                    factory = demonstration or session
                    async with factory(job["provider"], env, record) as endpoint:
                        answer, events = await _drive(
                            pw, http, env, plan, prompt, record, endpoint, started, startup, relay, strategy
                        )
                        # A demonstration must be stopped, not compiled, if the official grader rejects it.
                        if demonstration is not None:
                            _grade(record, judge, answer, events)
                            _check_fixture(record, relay)
            finally:
                if endpoint is not None:
                    record["cloud_ms"] = _ms(started) - sum(endpoint.after_release_ms)
            if demonstration is None:
                _grade(record, judge, answer, events)
    except asyncio.CancelledError:
        _save_cancelled_attempt(checkpoint, record, prompt, started)
        raise
    except SetupError as exc:
        print(str(exc), file=sys.stderr)
        record["outcome"] = "setup_error"
    except ViewportMismatch as exc:
        record["outcome"] = str(exc)
        record["actual_viewport"] = exc.actual
        print(
            f"{job['provider']} opened at {exc.actual[0]}×{exc.actual[1]}. "
            f"Expected {VIEWPORT['width']}×{VIEWPORT['height']}. Trial stopped before timing.",
            file=sys.stderr,
        )
    except AbortStudy as exc:
        record["outcome"] = str(exc)
    except TimeoutError:
        record["outcome"] = "timeout" if record["phase"] == "solve" else "startup_error"
    except httpx.HTTPError:
        record["outcome"] = "network_error"
    except Exception as exc:
        reason = re.search(r"net::ERR_[A-Z_]+", str(exc))
        if reason:
            record["network_failure"] = reason.group()
        trace = exc.__traceback__
        while trace:
            if trace.tb_frame.f_code.co_filename in {
                str(ROOT / f) for f in ("runner.py", "agent.py", "adapters.py", "recording.py")
            }:
                record["failure_line"] = trace.tb_lineno
                record["failure_file"] = trace.tb_frame.f_code.co_filename.split("/")[-1]
            trace = trace.tb_next
        record["outcome"] = {
            "startup": "startup_error",
            "solve": "solver_error",
            "grade": "grader_error",
            "fixture": "reset_error",
        }[record["phase"]]
    if record["phase"] == "fixture" and record["outcome"] != "setup_error":
        record["outcome"] = "setup_error"
        print(
            "WebArena setup failed. No paid trial started for this attempt. Check Docker or fixture settings.",
            file=sys.stderr,
        )
    if isinstance(relay, Relay):
        record["trial_relay"] = relay.snapshot()
    _check_fixture(record, relay)
    # Only the same-script study is meant to make no model call; anywhere else zero calls means lost usage.
    if record.pop("pending") or (not record["calls"] and plan.get("study") != "script"):
        record.update(usage_complete=False)
    if not record["usage_complete"]:
        record.update(input=None, output=None)
    record.update(elapsed_ms=_ms(started), prompt_hash=digest(prompt))
    return record


def _save(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")


async def run(plan, env, cases):
    """Fail closed on infrastructure errors. Never retry, change hosts or switch models."""
    judge = evaluator(origin_of(env))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    directory = ROOT / "runs" / stamp
    directory.mkdir(mode=0o700, parents=True)
    _save(directory / "plan.json", plan)
    rows = []
    journal = Journal(directory, plan)
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT, trust_env=False) as http, async_playwright() as pw:
        size = {"reuse": len(ARMS), "native": len(NATIVE_ARMS)}.get(plan["study"], 1)
        run_block = native_block if plan["study"] == "native" else block
        jobs = plan["schedule"]
        for i in range(0, len(jobs), size):
            job = jobs[i]
            args = pw, http, env, plan, cases[job["task"]], judge
            if size == 1:
                options = dict(strategy=script.drive, checkpoint=journal.checkpoint) if plan["study"] == "script" else {}
                row = await _attempt(job, *args, **options)
                stop = row["cleanup_failed"] or row["outcome"] not in VALID or not row["usage_complete"]
                group = [row]
            else:
                group, stop = await run_block(jobs[i : i + size], _attempt, *args, checkpoint=journal.checkpoint)
            rows.extend(journal.commit(group))
            if stop:
                break
    report = summarize(plan, rows)
    _save(directory / "summary.json", report)
    return directory, rows, report
