"""Offline integrity checks for exported WebArena reports, including untrusted submissions."""

import json
import stat

from constants import (
    ARMS,
    KEYS,
    MAX_ATTEMPT_BYTES,
    MAX_PLAN_BYTES,
    MAX_ROUNDS,
    MAX_SUMMARY_BYTES,
    MIN_PROVIDERS,
    ROOT,
)
from costs import charge, rates
from paired import expand
from script import SCRIPTS
from study import revision, schedule, summarize
from workload import digest, tasks


def _file(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("Expected a regular report file")
    return path.open("rb")


def _document(path, limit):
    with _file(path) as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Oversized report")
    return json.loads(raw)


def _check_schedule(plan, cases):
    reuse = plan["study"] == "reuse"
    minimum = 1 if plan["study"] in ("reuse", "script") else MIN_PROVIDERS
    rounds, providers = plan["rounds"], plan["providers"]
    if type(rounds) is not int or not 1 <= rounds <= MAX_ROUNDS:
        raise ValueError("Invalid rounds")
    if not isinstance(providers, list) or not minimum <= len(providers) <= len(KEYS):
        raise ValueError("Invalid provider count")
    if len(set(providers)) != len(providers) or not set(providers) <= KEYS.keys():
        raise ValueError("Invalid providers")
    jobs = plan["schedule"]
    per_task = len(providers) * rounds * (len(ARMS) if reuse else 1)
    if not isinstance(jobs, list) or not 0 < len(jobs) <= len(cases) * per_task:
        raise ValueError("Invalid schedule size")
    ids = list(dict.fromkeys(job["task"] for job in jobs))
    known = SCRIPTS if plan["study"] == "script" else cases
    if any(type(t) is not int or t not in known for t in ids) or len(jobs) != len(ids) * per_task:
        raise ValueError("Invalid task set")
    expected = schedule(providers, ids, rounds, plan["seed"])
    if reuse:
        expected = expand(expected, plan["seed"])
    if type(plan["seed"]) is not int or jobs != expected or plan["rates"] != rates(providers):
        raise ValueError("Schedule mismatch")
    if {str(i): digest(cases[i]) for i in ids} != plan["prompts"]:
        raise ValueError("Prompt mismatch")


def _attempts(path, plan):
    rows = []
    with _file(path) as stream:
        while line := stream.readline(MAX_ATTEMPT_BYTES + 1):
            if len(line) > MAX_ATTEMPT_BYTES or len(rows) >= len(plan["schedule"]):
                raise ValueError("Oversized attempt log")
            row = json.loads(line)
            if row.pop("trace_hash") != digest(row) or row["plan_hash"] != plan["plan_hash"]:
                raise ValueError("Trace mismatch")
            job = plan["schedule"][len(rows)]
            if (
                any(row[k] != v for k, v in job.items())
                or row["prompt_hash"] != plan["prompts"][str(job["task"])]
            ):
                raise ValueError("Unexpected attempt")
            if not row.get("skipped") and row["usd"] != charge(row, plan["day"]):
                raise ValueError("Cost mismatch")
            row.pop("steps", None)
            rows.append(row)
    return rows


def verify(directory):
    """Verify checksums, configuration and totals. This cannot authenticate the operator."""
    plan = _document(directory / "plan.json", MAX_PLAN_BYTES)
    cases, dataset = tasks()
    _check_schedule(plan, cases)
    if plan["plan_hash"] != digest({k: v for k, v in plan.items() if k != "plan_hash"}):
        raise ValueError("Changed protocol")
    if dataset != plan["dataset_hash"]:
        raise ValueError("Dataset mismatch")
    if plan["lock_hash"] != digest((ROOT / "uv.lock").read_text()):
        raise ValueError("Dependency lock mismatch")
    if plan["code_hash"] != revision():
        raise ValueError("Runner revision mismatch")
    rows = _attempts(directory / "attempts.jsonl", plan)
    report = summarize(plan, rows)
    if _document(directory / "summary.json", MAX_SUMMARY_BYTES) != report:
        raise ValueError("Report mismatch")
    return report
