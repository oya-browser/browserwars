"""Join native runs that were split across folders into one summary, dropping any task a run left unfinished."""

import json
import sys
from collections import Counter
from itertools import product
from pathlib import Path
from statistics import median

from constants import NATIVE_ARMS
from native import eligible_replays, report
from workload import digest

# A split run plans different tasks in each folder. Everything else in the plans must be identical.
VARIES = ("plan_hash", "prompts", "schedule")


def read_run(folder):
    """Read one run and refuse it unless its rows are an untampered, in-order prefix of its own plan."""
    plan = json.loads((folder / "plan.json").read_text())
    if plan["plan_hash"] != digest({k: v for k, v in plan.items() if k != "plan_hash"}):
        raise ValueError(f"Changed protocol in {folder.name}")
    rows = [json.loads(line) for line in (folder / "attempts.jsonl").read_text().splitlines()]
    for row, job in zip(rows, plan["schedule"], strict=False):
        body = {k: v for k, v in row.items() if k != "trace_hash"}
        if row["trace_hash"] != digest(body) or row["plan_hash"] != plan["plan_hash"]:
            raise ValueError(f"Trace mismatch in {folder.name}")
        if any(row[k] != v for k, v in job.items()):
            raise ValueError(f"Unexpected attempt in {folder.name}")
    if len(rows) > len(plan["schedule"]):
        raise ValueError(f"Oversized attempt log in {folder.name}")
    return plan, rows


def _finished(plan, rows):
    """Reject uneven plans before dropping any task interrupted partway through its scheduled pairs."""
    slots = set(product(plan["providers"], range(1, plan["rounds"] + 1), NATIVE_ARMS))
    scheduled = {}
    for job in plan["schedule"]:
        scheduled.setdefault(job["task"], []).append((job["provider"], job["round"], job["arm"]))
    full = len(slots)
    if any(len(jobs) != full or set(jobs) != slots for jobs in scheduled.values()):
        raise ValueError("Incomplete or duplicate native schedule")
    seen = Counter(r["task"] for r in rows)
    return [r for r in rows if seen[r["task"]] == full], [r for r in rows if seen[r["task"]] != full]


def _median(values):
    """A median with nothing behind it is unmeasured, never zero."""
    known = [v for v in values if v is not None]
    return round(median(known)) if known else None


def _arm(rows, arm, passed):
    """Pass count, the reason for every miss, and the rows that passed."""
    mine = [r for r in rows if r["arm"] == arm]
    good = [r for r in mine if passed(r)]
    return good, dict(passed=len(good), misses=dict(Counter(r["outcome"] for r in mine if not passed(r))))


def summarize_host(host):
    """Medians cover passed runs only: a failed run's clock measured the failure, not the task."""
    rows = host["attempts"]
    host = {k: v for k, v in host.items() if k != "attempts"}
    made, first = _arm(rows, "generate", lambda r: r["outcome"] == "pass")
    if any(r.get("skipped") and r["arm"] == "generate" and r["outcome"] == "not_measured" for r in rows):
        first.update(passed=None, misses={})
    # A failed first run never entered N+1. Keep it out of both the replay counts and timings.
    played, replay = _arm(eligible_replays(rows), "replay", lambda r: r["outcome"] == "pass")
    if host["replayed"] is None:
        played = []
        replay.update(passed=None, misses={})
    first.update(
        completion_ms=_median(r.get("completion_ms") for r in made),
        input=_median(r.get("generate_input") for r in made),
        output=_median(r.get("generate_output") for r in made),
    )
    calls = [r.get("replay_model_calls") for r in played]
    replay.update(
        completion_ms=_median(r.get("completion_ms") for r in played),
        model_calls=None if None in calls or not calls else sum(calls),
    )
    return dict(host, first=first, replay=replay)


def merged(folders):
    """One summary over every finished task. Refuses runs that differ, or that both finished the same task."""
    runs = [(folder.name, *read_run(folder)) for folder in folders]
    base = {k: v for k, v in runs[0][1].items() if k not in VARIES}
    if any({k: v for k, v in plan.items() if k not in VARIES} != base for _, plan, _ in runs):
        raise ValueError("Runs were planned differently")
    kept, discarded, owner, notes = [], [], {}, ["unverified provider regions", f"merged from {len(runs)} runs"]
    prompts = {}
    for name, plan, rows in runs:
        if any(row.get("cleanup_failed") for row in rows):
            raise ValueError("Cannot aggregate a native run with unconfirmed cleanup")
        done, dropped = _finished(plan, rows)
        for task in dict.fromkeys(r["task"] for r in done):
            if owner.setdefault(task, name) != name:
                raise ValueError(f"Task {task} finished in two runs")
            prompts[str(task)] = plan["prompts"].get(str(task))
        kept += done
        for task in dict.fromkeys(r["task"] for r in dropped):
            notes.append(f"task {task} discarded from {name}: incomplete block")
        discarded += [
            dict(run=name, **{k: r[k] for k in ("task", "provider", "arm", "outcome")})
            for r in dropped if not r.get("skipped")
        ]
    summary = report(dict(prompts=prompts), kept)
    if summary["exclusions"]:
        raise ValueError("Cannot aggregate an invalid native session")
    hosts = {name: summarize_host(host) for name, host in summary["native"].items()}
    return dict(
        study="native", runs=[name for name, _, _ in runs], tasks=sorted(owner), rounds=base["rounds"],
        day=base["day"], timeout_s=base["timeout_s"],
        errors=[], providers={}, exclusions=notes, discarded=discarded, native=hosts,
    )


if __name__ == "__main__":
    paths = [Path(p) for p in sys.argv[1:]]
    out = paths[0].parent / "+".join(p.name for p in paths)
    out.mkdir(exist_ok=True)
    (out / "summary.json").write_text(json.dumps(merged(paths), indent=2, sort_keys=True) + "\n")
    print(out / "summary.json")
