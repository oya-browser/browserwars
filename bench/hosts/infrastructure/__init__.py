"""Separate offline infrastructure planning from billable host sessions and WebArena grading."""

import asyncio
import json
import re
import sys

from constants import KEYS, OYA_PROD_ORIGIN, ROOT, oya_origin
from .constants import STUDIES
from .store import Evidence

PLAN_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9 ._-]{0,31}")
DASHBOARD = "Check provider dashboards for remaining sessions and profiles. No automatic retry."


def validate(args, parser):
    """Refuse unsupported flags before task discovery or reading settings."""
    if any((args.tasks, args.expanded, args.all, args.list, args.verify, args.rounds is not None, args.seed is not None)):
        parser.error("Infrastructure studies have one fixed protocol. Use --providers to select hosts.")
    if args.plan_label is not None and (args.study != "concurrency" or len(args.providers) != 1
                                        or not PLAN_NAME.fullmatch(args.plan_label)):
        parser.error("Use --plan-label with one concurrency provider and a short public plan name.")
    if args.study == "concurrency" and args.run and not args.plan_label:
        parser.error("Concurrency needs one --providers entry and its public --plan-label.")
    return args


def plan(args):
    """Publish an upper bound on sessions without looking for credentials or starting an SDK."""
    protocol = STUDIES[args.study]
    return dict(protocol="browserwars-infra/1", study=args.study, providers=args.providers,
                settings=protocol, plan_label=args.plan_label,
                max_billable_sessions=len(args.providers) * protocol.get("sessions", 1))


async def collect(manifest, env, store, pw, measure):
    """Stop immediately when a release is uncertain. A partial schedule has no final summary."""
    rows = []
    store.write("plan", manifest)
    for name in manifest["providers"]:
        store.write("progress", dict(pending=name, attempts=rows))
        row = await measure(manifest["study"], name, pw, env)
        rows.append(row)
        store.write("progress", dict(pending=None, attempts=rows))
        if row["cleanup_failed"]:
            return dict(complete=False, attempts=rows)
    result = dict(complete=True, attempts=rows, plan=manifest)
    store.write("summary", result)
    return result


async def _live(manifest, env, store):
    from playwright.async_api import async_playwright
    from .runner import attempt

    async with async_playwright() as pw:
        return await collect(manifest, env, store, pw, attempt)


def execute(args, read_settings):
    """Read keys only for explicit live runs. No model, WebArena lease or user URL is needed."""
    manifest = plan(args)
    if not args.run:
        print(json.dumps(dict(mode="plan", plan=manifest)))
        return 0
    print(json.dumps(manifest), file=sys.stderr, flush=True)
    env = read_settings()
    if any(not env.get(key) for name in args.providers for key in KEYS[name]):
        sys.exit("Missing provider settings. Check .env before starting sessions.")
    if "oya" in args.providers and oya_origin(env) != OYA_PROD_ORIGIN:
        sys.exit("Infrastructure studies require fresh cloud sessions. Remove the Oya origin override.")
    store = Evidence(ROOT / "runs")
    print("Evidence", store.directory, file=sys.stderr, flush=True)
    try:
        result = asyncio.run(_live(manifest, env, store))
    except BaseException:
        print(DASHBOARD, file=sys.stderr)
        raise
    print(json.dumps(result))
    if not result["complete"]:
        print(DASHBOARD, file=sys.stderr)
        return 2
    return int(any(r["outcome"] != "measured" for r in result["attempts"]))
