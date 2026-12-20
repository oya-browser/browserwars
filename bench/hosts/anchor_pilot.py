"""An explicit, isolated Anchor Automation Tasks pair. Never backfill the original first-run cohort."""

import argparse
import asyncio
import json
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

import anchorbrowser
import httpx
from playwright.async_api import async_playwright

from agent import AbortStudy
from anchor_demo import Demonstration
from anchor_native import navigate, target, verify_target
from anchor_pilot_report import ROUTES, export, measurements
from anchor_workflow import AnchorWorkflow
from constants import (ANCHOR_DEMO_METHOD, ANCHOR_GENERATION_TIMEOUT, ANCHOR_PILOT_METHOD, ANCHOR_PILOT_TASK,
                       MODEL_DEFAULT, MS, RELEASE_TIMEOUT, REQUEST_TIMEOUT, ROOT, SEED)
from journal import Journal
from native import STAY
from providers import anchor_client
from recording import extract
from runner import _attempt
from settings import read_settings
from study import manifest, origin_of, validate_live
from workload import digest, evaluator, tasks


def pilot_plan(env, cases, dataset, demonstration=False):
    """Use the native study's exact prompt, time budget, model and prepared WebArena fixture."""
    args = SimpleNamespace(study="native", tasks=[ANCHOR_PILOT_TASK], providers=["anchor"], rounds=1, seed=SEED)
    plan = manifest(args, env, cases, dataset)
    if plan["model"] != MODEL_DEFAULT or plan["fixture_mode"] != "hosted":
        raise ValueError("Expected the hosted native study settings")
    del plan["plan_hash"]
    plan.update(study="anchor-automation", conversion_timeout_s=ANCHOR_GENERATION_TIMEOUT,
                mechanisms={"anchor": ANCHOR_DEMO_METHOD if demonstration else ANCHOR_PILOT_METHOD},
                ai_fallback_enabled=False)
    return dict(plan, plan_hash=digest(plan))


def _instruction(prompt):
    return prompt.split("Final answer:")[0] + STAY


def _strategy(workflow):
    async def drive(page, http, env, model, prompt, row, first, endpoint):
        if row["arm"] == "generate":
            workflow.first_session = endpoint.anchor_session_id
            await navigate(page, endpoint, row, _instruction(prompt), model)
        else:
            await target(page)
            await workflow.replay(endpoint.anchor_session_id, row)
            verify_target(page)
        return await extract(page, http, env, model, prompt, row)

    return drive


async def _convert(workflow, prompt, row, journal):
    """Checkpoint before requesting generation and before allowing a fresh paid browser."""
    started = monotonic()
    row.update(conversion="requested", cleanup_task="unknown", name_hash=digest(workflow.name))
    journal.checkpoint([row])
    try:
        async with asyncio.timeout(ANCHOR_GENERATION_TIMEOUT):
            await workflow.generate(_instruction(prompt))
            row["conversion"] = "ready"
            journal.checkpoint([row])
            row["planned_agents"] = await workflow.configure()
            row.update(fallback_disabled=True, version_pinned=bool(workflow.version))
            return True
    except anchorbrowser.APIStatusError as exc:
        row["conversion_error"] = f"http_{exc.status_code}"
    except AbortStudy as exc:
        row["conversion_error"] = str(exc)
    except TimeoutError:
        row["conversion_error"] = "timeout"
    except Exception:
        row["conversion_error"] = "provider_error"
    finally:
        row["conversion_ms"] = round((monotonic() - started) * MS) + row.get("submission_ms", 0)
        journal.checkpoint([row])
    return False


async def _cleanup(workflow, row):
    if not workflow.task_id:
        return
    try:
        async with asyncio.timeout(RELEASE_TIMEOUT):
            await workflow.remove()
            row["cleanup_task"] = "deleted"
    except Exception:
        row["cleanup_task"] = "unknown"


async def _arm(job, attempt, drive, rows, journal):
    """Keep a cancelled arm alongside any finished arm while the task is being removed."""
    position = len(rows)

    def save(group, finalized=False):
        rows[position:] = group
        journal.checkpoint(rows, finalized=finalized)

    row = await attempt(job, drive, save)
    save([row])
    return row


async def pair(workflow, plan, prompt, journal, attempt):
    """Convert a passing first run once. A demonstration can allocate a task before grading."""
    first, replay = plan["schedule"]
    drive, rows = _strategy(workflow), []
    try:
        row = await _arm(first, attempt, drive, rows, journal)
        if row["outcome"] == "pass" and not row["cleanup_failed"]:
            print("First run passed. Checking workflow generation.", file=sys.stderr)
            if await _convert(workflow, prompt, row, journal):
                print("Fallback disabled. Preparing a new session for replay.", file=sys.stderr)
                second = await _arm(replay, attempt, drive, rows, journal)
                second["replay_agent_steps"] = await workflow.agent_steps()
    finally:
        await _cleanup(workflow, rows[0] if rows else {})
        journal.checkpoint(rows)
    if len(rows) == 1:
        rows.append(dict(replay, skipped=True, outcome="not_measured", cleanup_failed=False,
                         usage_complete=False, prompt_hash=digest(prompt)))
    journal.checkpoint(rows, finalized=True)
    return journal.commit(rows)


async def _collect(plan, env, prompt):
    """Create private evidence and use the normal hosted runner for both browser lifetimes."""
    validate_live(env, ["anchor"], "native")
    judge = evaluator(origin_of(env))
    directory = ROOT / "runs" / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    directory.mkdir(mode=0o700, parents=True)
    (directory / "plan.json").write_text(json.dumps(plan, indent=2, sort_keys=True))
    journal = Journal(directory, plan)
    print("Pilot evidence", directory.name, file=sys.stderr)
    async with (httpx.AsyncClient(timeout=REQUEST_TIMEOUT, trust_env=False) as http,
                async_playwright() as pw, anchor_client(env) as client):
        demo = plan["mechanisms"]["anchor"] == ANCHOR_DEMO_METHOD
        workflow = Demonstration(client, _instruction(prompt), journal.checkpoint) if demo else AnchorWorkflow(client)
        async def attempt(job, drive, save):
            factory = workflow.session if demo and job["arm"] == "generate" else None
            return await _attempt(job, pw, http, env, plan, prompt, judge, drive, checkpoint=save,
                                  demonstration=factory)
        return await pair(workflow, plan, prompt, journal, attempt)


async def run(demonstration=False):
    """Playwright transport debugging can print the private CDP URL outside Python logging."""
    if "DEBUGP" in os.environ or os.getenv("DEBUG"):
        print("Unset DEBUG and DEBUGP before running a live pilot to keep browser credentials private.", file=sys.stderr)
        return 1
    env = read_settings()
    cases, dataset = tasks()
    plan = pilot_plan(env, cases, dataset, demonstration)
    first, replay = await _collect(plan, env, cases[ANCHOR_PILOT_TASK])
    if any(r["cleanup_failed"] for r in (first, replay)) or first.get("cleanup_task") == "unknown":
        print("Cleanup unconfirmed. Check the owned pilot before any further run.", file=sys.stderr)
        return 1
    try:
        measurements(first, replay, ROUTES[plan["mechanisms"]["anchor"]])
    except (KeyError, ValueError, TypeError):
        print("No valid pilot measurement. Check the private journal for setup or provider errors.", file=sys.stderr)
        return 1
    print("Pilot finished. Replay submitted:", "yes" if replay.get("replay") else "no")
    return 0


def main():
    """Default to an offline plan. No session IDs, workflow code or vendor errors reach the console."""
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--demonstration", action="store_true", help="Use explicit demonstration event capture")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="Run one billable Anchor pair on hosted WebArena")
    mode.add_argument("--export", type=Path, help="Validate private pilot evidence offline and emit public fields")
    args = parser.parse_args()
    if args.export:
        try:
            print(json.dumps(export(args.export), sort_keys=True, indent=2))
        except (OSError, KeyError, ValueError, TypeError):
            print("Could not validate the pilot evidence.", file=sys.stderr)
            return 1
        return 0
    if not args.run:
        print(f"Plan only. Anchor task {ANCHOR_PILOT_TASK}, one first run, conversion and at most one replay.")
        return 0
    return asyncio.run(run(args.demonstration))


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    try:
        sys.exit(main())
    except (Exception, KeyboardInterrupt):
        sys.exit("Anchor pilot interrupted. Check the private checkpoint and session cleanup.")
