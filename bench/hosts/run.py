"""Plan a WebArena host comparison offline, run deliberately, or verify exported arithmetic."""

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

import infrastructure
from adapters import readiness
from constants import (
    EXPANDED,
    KEYS,
    MAX_ROUNDS,
    MECHANISMS,
    NATIVE_MECHANISMS,
    NATIVE_FIRST_ONLY,
    OYA_PROD_ORIGIN,
    MIN_PROVIDERS,
    ROUNDS,
    SEED,
    SHOWN_TASKS,
)
from evidence import verify
from settings import read_settings
from study import manifest, missing, validate_live
from script import SCRIPTS
from workload import tasks


def parse():
    """Keep paid work behind a distinct flag, independent of the contents of .env."""
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="Start billable cloud sessions and Gemini requests")
    mode.add_argument("--dry-run", action="store_true", help="Plan only (default)")
    mode.add_argument("--verify", type=Path, metavar="DIRECTORY", help="Recompute an exported report offline")
    mode.add_argument("--list", action="store_true", help="List supported WebArena task IDs")
    parser.add_argument("--providers", nargs="+", choices=KEYS, default=list(KEYS))
    parser.add_argument("--study", choices=["baseline", "reuse", "native", "script", *infrastructure.STUDIES], default="baseline")
    parser.add_argument("--plan-label", help="Public account tier for a single-host concurrency run")
    task = parser.add_mutually_exclusive_group()
    task.add_argument("--tasks", nargs="+", type=int)
    task.add_argument("--expanded", action="store_true", help="Dashboard, reviews, filtering and search")
    task.add_argument("--all", action="store_true", help="Every eligible read-only task (see --list)")
    parser.add_argument("--rounds", type=int)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--json", action="store_true", help="Write machine-readable output to stdout")
    args = parser.parse_args()
    if len(set(args.providers)) != len(args.providers):
        parser.error("Duplicate providers.")
    if args.study in infrastructure.STUDIES:
        return infrastructure.validate(args, parser)
    if args.plan_label is not None:
        parser.error("--plan-label applies only to concurrency.")
    args.rounds = ROUNDS if args.rounds is None else args.rounds
    args.seed = SEED if args.seed is None else args.seed
    args.tasks = args.tasks or _selected(args)
    if not 1 <= args.rounds <= MAX_ROUNDS:
        parser.error("Choose 1–100 rounds.")
    if args.study == "baseline" and len(args.providers) < MIN_PROVIDERS:
        parser.error("The baseline study needs at least two providers.")
    if len(set(args.tasks)) != len(args.tasks):
        parser.error("Duplicate participants or tasks.")
    return args


def _selected(args):
    """The task set a flag names. The full suite is read from the installed dataset, never from a list kept here."""
    if args.all:
        return sorted(tasks()[0])
    return list(EXPANDED) if args.expanded else [344] if args.study in ("reuse", "native", "script") else [41]


def _integration(study, name):
    """What the optimized or native arm runs for this host, and whether its runtime is installed."""
    if study == "script":
        return ["same Playwright script, run from the runner over CDP"]
    if study == "native":
        if name not in NATIVE_MECHANISMS:
            return ["no native replay feature"]
        scope = "first run only" if name in NATIVE_FIRST_ONLY else "first run and replay"
        return [NATIVE_MECHANISMS[name], scope, readiness(name)]
    return [MECHANISMS[name], readiness(name)] if study == "reuse" else []


def _billable(plan):
    """Planned native placeholders keep the journal aligned but cannot create paid sessions."""
    if plan["study"] != "native":
        return len(plan["schedule"])
    return sum(job["provider"] in NATIVE_MECHANISMS and
               (job["arm"] == "generate" or job["provider"] not in NATIVE_FIRST_ONLY)
               for job in plan["schedule"])


def display(report, machine, directory):
    """Keep raw page content and provider exceptions out of both output formats."""
    if machine:
        print(json.dumps({"directory": str(directory), "summary": report}))
        return
    print(
        "Diagnostic only — " + ", ".join(report["exclusions"])
        if report["exclusions"]
        else "Matched observations"
    )
    if report.get("study") == "native":
        from output import show_native

        return show_native(report)
    if report.get("study") == "script":
        from output import show_script

        show_script(report)
        print("Evidence", directory)
        return
    for provider, stats in report["providers"].items():
        if "pairs" in stats:
            from output import show_pairs

            show_pairs(provider, stats)
            continue
        print(
            provider,
            " ".join(f"{key}={value if value is not None else 'Unmeasured'}" for key, value in stats.items()),
        )
    for task, group in report["tasks"].items():
        print("Task", task, " ".join(f"{p}={m['passed']}/{m['attempts']}" for p, m in group.items()))
    for issue in report["errors"]:
        print(issue["provider"], "task", issue["task"], "round", issue["round"], issue["outcome"])
    from output import show_costs

    show_costs(report)
    print("Evidence", directory)


def _runner_line(plan):
    region = plan.get("runner_region")
    if not region:
        return "Runner location not declared. Set BENCH_RUNNER_REGION to print it beside the results."
    return f"Runner location {region} (declared by the operator, not verified)"


def _refuse_unscripted(args):
    """Only tasks with a checked-in script can run in that study; say so before any setting is read."""
    unscripted = [t for t in args.tasks if t not in SCRIPTS]
    if args.study == "script" and unscripted:
        noun = "task" if len(unscripted) == 1 else "tasks"
        named = f"{noun} {', '.join(map(str, unscripted))}" if len(unscripted) <= SHOWN_TASKS else (
            f"{len(unscripted)} of the selected tasks")
        sys.exit(f"No checked-in script for {named}. "
                 "The script study runs task 344 only. Remove --tasks, --expanded or --all.")


def preview(args, plan, absent):
    """Show the exact schedule and missing setting names without printing their values."""
    if args.json and not args.run:
        print(
            json.dumps(
                {
                    "plan": plan,
                    "missing": absent,
                    "attempts": len(plan["schedule"]),
                    "integrations": {p: readiness(p) for p in args.providers}
                    if args.study == "reuse"
                    else {},
                }
            )
        )
        return
    target = sys.stderr if args.json else sys.stdout
    print(
        "Starting cloud study." if args.run and not absent else "Plan only. No resources created.",
        file=target,
    )
    print(
        "WebArena Verified",
        plan["versions"]["webarena-verified"],
        "·",
        plan["model"] or "no model",
        "·",
        _billable(plan),
        "maximum billable sessions · seed",
        plan["seed"],
        file=target,
    )
    print(f"{plan['viewport']} · {plan['max_calls']} calls · {plan['timeout_s']} s per task", file=target)
    if plan["fixture_mode"] == "hosted":
        print(plan["transport"], plan["origin"], file=target)
        if not args.run:
            print("Access and readiness unchecked", file=target)
    else:
        print("WebArena", plan["fixture_mode"], "·", plan["transport"], file=target)
    print(plan["locale"], "·", plan["timezone"], file=target)
    print("Image", plan["image_digest"] or "Missing", file=target)
    print("Provider regions", plan["region_status"], file=target)
    if plan["region_status"] == "unverified":
        print("Diagnostic only. Provider placement is unverified.", file=target)
    if "oya" in args.providers and plan["oya_origin"] != OYA_PROD_ORIGIN:
        print("Oya at", plan["oya_origin"], "· a measurement of an unreleased server, never a published result", file=target)
    if args.study == "script":
        print(_runner_line(plan), file=target)
    for name in args.providers:
        state = "missing key or project" if set(KEYS[name]).intersection(absent) else "keys present"
        print(
            name, state, *_integration(args.study, name), file=target
        )
    if absent:
        print("Missing in .env", ", ".join(absent), file=target)
    for job in plan["schedule"]:
        print(
            f"Task {job['task']} · round {job['round']} · {job['provider']}", job.get("arm", ""), file=target
        )


def main():
    """Read only the runner's private .env. Offline verification never needs credentials."""
    logging.disable(logging.CRITICAL)
    args = parse()
    if args.study in infrastructure.STUDIES:
        return infrastructure.execute(args, read_settings)
    if args.verify:
        display(verify(args.verify), args.json, args.verify)
        return 0
    cases, dataset = tasks()
    if args.list:
        print(json.dumps(sorted(cases)))
        return 0
    _refuse_unscripted(args)
    if not set(args.tasks).issubset(cases):
        sys.exit("Unsupported task. Use --list for eligible shopping-admin retrieval IDs.")
    env = read_settings()
    plan = manifest(args, env, cases, dataset)
    absent = missing(env, args.providers, args.study)
    if plan["fixture_mode"] == "incomplete":
        preview(args, plan, absent)
        return 2
    if args.run and not absent:
        validate_live(env, args.providers, args.study)
    preview(args, plan, absent)
    if not args.run:
        return 0
    if absent:
        return 2
    from runner import run

    directory, rows, report = asyncio.run(run(plan, env, cases))
    for row in rows:
        if row["cleanup_failed"] or (row.get("phase") == "startup" and not row.get("browser_build")):
            print(
                row["provider"],
                "Check the provider dashboard for a remaining trial session.",
                file=sys.stderr,
            )
    display(report, args.json, directory)
    return int(bool(report["exclusions"]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("Interrupted. Check provider dashboards for active sessions.")
    except Exception as error:
        sys.exit(
            f"{type(error).__name__}. Check the plan, .env settings and evidence files. No automatic retry."
        )
