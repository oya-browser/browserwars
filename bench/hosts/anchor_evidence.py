"""Validate a separate Anchor run against the original native study before exporting public numbers."""

import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from anchor_native import ROUTED
from constants import MODEL_DEFAULT, MS, NATIVE_ARMS, NATIVE_MECHANISMS, NATIVE_SAMPLE_SIZE, TIMEOUT
from merge import read_run, summarize_host
from native import expand, report
from study import schedule
from workload import digest, tasks

# Different provider, collection date and runner adapter. All task and fixture settings must agree.
DIFFERENCES = {"code_hash", "day", "mechanisms", "plan_hash", "prompts", "providers", "rates", "schedule"}


def _settings(plan):
    return {k: v for k, v in plan.items() if k not in DIFFERENCES}


def read_anchor_run(folder, interrupted=False):
    """Check the source date, paired journal integrity and prompt hashes before any public export."""
    if not re.fullmatch(r"[0-9]{8}T[0-9]{12}Z", folder.name):
        raise ValueError("Expected a dated evidence folder")
    plan, rows = read_run(folder)
    day = datetime.strptime(folder.name, "%Y%m%dT%H%M%S%fZ").date().isoformat()
    if plan["day"] != day or not rows or len(rows) % len(NATIVE_ARMS):
        raise ValueError("Missing pair or incorrect date")
    if not interrupted and len(rows) != len(plan["schedule"]):
        raise ValueError("Incomplete or incorrectly dated study")
    if any(r["prompt_hash"] != plan["prompts"][str(r["task"])] for r in rows):
        raise ValueError("Recorded prompt differs from the plan")
    return plan, rows


def _sample(base):
    ids = list(dict.fromkeys(job["task"] for job in base["schedule"]))
    cases, dataset = tasks()
    if len(ids) != NATIVE_SAMPLE_SIZE or base["dataset_hash"] != dataset:
        raise ValueError("Unexpected task set or dataset")
    if base["prompts"] != {str(t): digest(cases[t]) for t in ids}:
        raise ValueError("Unexpected prompts")
    return ids


def _compare(base, plan, ids):
    if _settings(plan) != _settings(base) or plan["model"] != MODEL_DEFAULT or plan["timeout_s"] != TIMEOUT:
        raise ValueError("Protocol mismatch")
    if (plan["study"] != "native" or plan["fixture_mode"] != "hosted" or
            plan["providers"] != ["anchor"] or plan["rounds"] != 1):
        raise ValueError("Expected a single Anchor native round")
    if plan.get("mechanisms", {}).get("anchor") != NATIVE_MECHANISMS["anchor"]:
        raise ValueError("Unexpected Anchor tool")
    if not ids or plan["schedule"] != expand(schedule(["anchor"], ids, 1, base["seed"])):
        raise ValueError("Unexpected Anchor schedule")
    if plan["prompts"] != {str(t): base["prompts"][str(t)] for t in ids}:
        raise ValueError("Changed task instructions")


def validate_first(row):
    """Validate completed navigation independently of Google's shared answer extraction."""
    ms = row.get("completion_ms")
    if row.get("direct_dashboard") is not True or not row.get("start_hash") or row.get("skipped"):
        raise ValueError("Missing prepared page")
    if type(ms) is not int or ms < 0 or row.get("artifact") is not None:
        raise ValueError("Invalid attempt")
    expired = row["outcome"] == "timeout" and row["phase"] == "solve" and ms >= TIMEOUT * MS
    # A cancelled navigation has no final response containing agent metadata.
    if expired and "agent_model" not in row:
        return
    if row.get("agent_model") not in (MODEL_DEFAULT, ROUTED[MODEL_DEFAULT]):
        raise ValueError("Unverified navigation model")
    if row["outcome"] == "generation_failed" and row.get("agent_status") in ("partial", "error"):
        return
    if row.get("agent_status") != "success":
        raise ValueError("Unexpected agent status")
    if not expired:
        validate_grade(row)


def validate_grade(row):
    """Verify that the official grader received a fresh shared extraction for this answer."""
    if row.get("model_version") != ROUTED[MODEL_DEFAULT] or row.get("calls") != 1:
        raise ValueError("Missing shared extraction")
    if row["outcome"] == "extraction_failed" and row["phase"] == "solve":
        return
    if row["phase"] != "grade" or row["outcome"] not in ("pass", "fail") or not row.get("answer_hash"):
        raise ValueError("Missing official grade")


def _validate(rows, stopped=None):
    for row in rows:
        if row.get("cleanup_failed") is not False:
            raise ValueError("Unconfirmed cleanup")
        if row["arm"] == "generate":
            if row is not stopped:
                validate_first(row)
        elif (row.get("skipped") is not True or row["outcome"] != "not_measured" or
              "replay_model_calls" in row or "completion_ms" in row):
            raise ValueError("Unexpected replay")


def _unstarted(row, reason):
    """Only a final rejected creation can be excluded. Never retry a graded or timed-out attempt."""
    if row["outcome"] != reason or row["phase"] != "startup" or row.get("calls") != 0:
        raise ValueError("Expected an unstarted session")
    if any(row.get(k) is not None for k in ("cloud_ms", "startup_ms", "direct_dashboard", "start_hash",
                                             "agent_model", "completion_ms")):
        raise ValueError("Browser already started")
    return dict(task=row["task"], outcome=reason)


def _segment(base, folder, ids, reason=None):
    plan, rows = read_anchor_run(folder, interrupted=bool(reason))
    _compare(base, plan, ids)
    stopped = rows[-len(NATIVE_ARMS)] if reason else None
    _validate(rows, stopped)
    interruption = _unstarted(stopped, reason) if stopped else None
    scored = rows[:-len(NATIVE_ARMS)] if stopped else rows
    source = dict(run=folder.name, day=plan["day"], tasks=[r["task"] for r in scored if r["arm"] == "generate"],
                  interruption=interruption)
    return scored, source


def _split(base, ids, original, declined, resume):
    """A second, empty segment confirmed billing on the next task. Resume the entire unstarted suffix."""
    rows, first = _segment(base, original, ids, "startup_error")
    remaining = ids[len(first["tasks"]):]
    extra, refused = _segment(base, declined, remaining[1:], "anchor_start_http_402")
    if extra or not rows:
        raise ValueError("Expected only a rejected creation in the billing interruption")
    if not resume:
        return rows, [first, refused]
    tail, last = _segment(base, resume, remaining)
    return rows + tail, [first, refused, last]


def _scores(plan, rows):
    models = Counter(r["agent_model"] for r in rows[::2] if "agent_model" in r)
    data = report(plan, rows)
    if not models or data["exclusions"]:
        raise ValueError("Unverified study")
    first = summarize_host(data["native"]["anchor"])["first"]
    first.update(input=None, output=None)
    return dict(agent_models=models, extraction_model=ROUTED[MODEL_DEFAULT] if first["passed"] else None,
                first=first, replay=None)


def supplement(reference, original, declined=None, resume=None):
    """Export only verified aggregate values and source dates. Missing tasks stay unranked."""
    base, _ = read_anchor_run(reference)
    ids = _sample(base)
    if resume and not declined:
        raise ValueError("A continuation requires both interruption records")
    if declined:
        rows, sources = _split(base, ids, original, declined, resume)
    else:
        rows, source = _segment(base, original, ids)
        sources = [source]
    runs = [s["run"] for s in sources]
    scored = [task for s in sources for task in s["tasks"]]
    if runs != sorted(set(runs)) or scored != ids[:len(scored)] or (resume and scored != ids):
        raise ValueError("Duplicate, missing or out-of-order evidence")
    return dict(reference=reference.name, sources=sources, tasks=ids, rounds=base["rounds"],
                timeout_s=base["timeout_s"], requested=MODEL_DEFAULT, **_scores(base, rows))


if __name__ == "__main__":
    print(json.dumps(supplement(*map(Path, sys.argv[1:])), sort_keys=True, indent=2))
