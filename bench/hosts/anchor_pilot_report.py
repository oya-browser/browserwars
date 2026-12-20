"""Reproduce a dated, unranked Anchor pilot from its paired journal, excluding all private handles."""

from anchor_evidence import read_anchor_run, validate_first, validate_grade
from constants import (ANCHOR_DEMO_METHOD, ANCHOR_GENERATION_TIMEOUT, ANCHOR_PILOT_METHOD,
                       ANCHOR_PILOT_TASK, HOSTED_ORIGIN, MODEL_DEFAULT, MS, TIMEOUT)
from native import expand
from workload import digest, tasks

ROUTES = {ANCHOR_PILOT_METHOD: "session", ANCHOR_DEMO_METHOD: "demonstration"}


def _protocol(plan):
    cases, dataset = tasks()
    expected = expand([dict(provider="anchor", round=1, task=ANCHOR_PILOT_TASK)])
    if (plan["study"] != "anchor-automation" or plan["schedule"] != expected or plan["rounds"] != 1
            or plan["model"] != MODEL_DEFAULT or plan["timeout_s"] != TIMEOUT or plan["providers"] != ["anchor"]
            or plan["ai_fallback_enabled"] is not False or plan["conversion_timeout_s"] != ANCHOR_GENERATION_TIMEOUT):
        raise ValueError("Unexpected pilot protocol")
    if (plan["fixture_mode"] != "hosted" or plan["origin_hash"] != digest(HOSTED_ORIGIN)
            or plan["dataset_hash"] != dataset or plan["prompts"] != {str(ANCHOR_PILOT_TASK): digest(cases[ANCHOR_PILOT_TASK])}):
        raise ValueError("Changed fixture or prompt")
    return ROUTES[plan["mechanisms"]["anchor"]]


def _number(value, optional=False):
    if value is None and optional:
        return None
    if type(value) is not int or value < 0:
        raise ValueError("Expected a nonnegative measurement")
    return value


def _replay(first, row):
    if row.get("skipped") is True:
        if row["outcome"] != "not_measured" or row.get("replay") or "replay_model_calls" in row:
            raise ValueError("Unexpected result on a skipped replay")
        return None
    if (first.get("fallback_disabled") is not True or first.get("conversion") != "ready"
            or first.get("version_pinned") is not True):
        raise ValueError("Unverified replay configuration")
    if row.get("direct_dashboard") is not True or not row.get("start_hash"):
        raise ValueError("Missing replay start")
    if row["outcome"] in ("pass", "fail", "extraction_failed"):
        if row.get("replay") != "completed" or row.get("session_verified") is not True:
            raise ValueError("Unverified replay session")
        validate_grade(row)
    elif row["outcome"] not in ("timeout", "replay_failed") or row["phase"] != "solve" or not row.get("replay"):
        raise ValueError("Unconfirmed replay result")
    elif row["outcome"] == "replay_failed" and row.get("session_verified") is not True:
        raise ValueError("Unverified failed replay")
    elif row["outcome"] == "timeout" and row["completion_ms"] < TIMEOUT * MS:
        raise ValueError("Early replay timeout")
    return dict(outcome=row["outcome"], elapsed_ms=_number(row["completion_ms"]),
                agent_steps=_number(row.get("replay_agent_steps"), True),
                model_calls=_number(row.get("replay_model_calls"), True))


def measurements(first, replay, route):
    """Distinguish measured misses from setup, identity or infrastructure failures in both tools."""
    if any(r.get("cleanup_failed") is not False for r in (first, replay)):
        raise ValueError("Unconfirmed cleanup")
    validate_first(first)
    if first.get("cleanup_task") != "deleted" and (first["outcome"] == "pass" or route == "demonstration"):
        raise ValueError("Unconfirmed task removal")
    if first["outcome"] != "pass":
        if first.get("conversion") or _replay(first, replay) is not None:
            raise ValueError("Unexpected conversion after a miss")
        return None
    if route == "demonstration" and first.get("demonstration") != "submitted":
        raise ValueError("No confirmed recording")
    if route == "session" and "demonstration" in first:
        raise ValueError("Unexpected recording on existing session")
    result = first.get("conversion_error") or first.get("conversion")
    if result not in {"ready", "generation_failed", "timeout"}:
        raise ValueError("Unknown conversion result")
    if (result == "ready") == bool(replay.get("skipped")):
        raise ValueError("Inconsistent generation and replay evidence")
    return dict(first=dict(outcome="pass", elapsed_ms=_number(first["completion_ms"])),
                generation=dict(outcome=result, elapsed_ms=_number(first["conversion_ms"]),
                                planned_agents=_number(first.get("planned_agents"), True)),
                replay=_replay(first, replay))


def export(folder):
    """Publish workflow trials only. Keep first-run misses in the private dated journal."""
    plan, rows = read_anchor_run(folder)
    route = _protocol(plan)
    data = measurements(*rows, route)
    if data is None:
        raise ValueError("No passing first run")
    return dict(run=folder.name, day=plan["day"], route=route, task=ANCHOR_PILOT_TASK, **data)
