"""One isolated three-arm experiment. Clean up the artifact before beginning another block."""

import asyncio
from time import perf_counter

from adapters import Artifact, readiness
from agent import AbortStudy
from constants import MS, REQUEST_TIMEOUT
from recording import Capture, strategy
from study import VALID


def _skip(job, reason, plan):
    return dict(
        job,
        skipped=True,
        outcome=reason,
        usage_complete=False,
        cleanup_failed=False,
        prompt_hash=plan["prompts"][str(job["task"])],
    )


async def _save(artifact, capture, row, env, prompt):
    row["action_count"] = len(capture.steps)
    if row["outcome"] != "pass" or not row["usage_complete"] or row["cleanup_failed"]:
        return "first_unsuccessful"
    if not capture.steps:
        return "no_actions"
    if not all(capture.steps):
        return "ambiguous_recording"
    started = perf_counter()
    try:
        async with asyncio.timeout(REQUEST_TIMEOUT):
            await artifact.save(capture.steps, row, env, prompt)
        return "saved"
    except AbortStudy as exc:
        return str(exc)
    except Exception:
        return "conversion_failed"
    finally:
        row["conversion_ms"] = round((perf_counter() - started) * MS)


async def block(jobs, attempt, pw, http, env, plan, prompt, judge, *, checkpoint=None):
    """Even a failed conversion gets a fresh control when the first prompt was healthy."""
    rows, capture, artifact = [], Capture(), Artifact()
    stop = False
    try:
        for job in jobs:
            if readiness(job["provider"]) == "Unavailable":
                rows.append(_skip(job, "unavailable", plan))
                continue
            if job["arm"] == "optimized" and rows[0].get("artifact") != "saved":
                rows.append(_skip(job, "no_artifact", plan))
                continue
            recorder = capture if job["arm"] == "first" else None
            row = await attempt(job, pw, http, env, plan, prompt, judge, strategy(recorder, artifact.replay))
            rows.append(row)
            if checkpoint:
                checkpoint(rows)
            if recorder:
                row["artifact"] = await _save(artifact, capture, row, env, prompt)
                if checkpoint:
                    checkpoint(rows)
            if row["outcome"] == "cache_miss":
                row["replay"] = "miss"
            failed_replay = job["arm"] == "optimized" and row.get("replay") in {"attempted", "miss"}
            if row["phase"] == "startup" and row.get("browser_build") and not row["cleanup_failed"]:
                # A known, released session failed to load the dashboard. Do not retry or replace it.
                rows.extend(_skip(j, "startup_failed", plan) for j in jobs[len(rows) :])
                break
            if row["cleanup_failed"] or (
                not failed_replay and (row["outcome"] not in VALID or not row["usage_complete"])
            ):
                stop = True
                break
    finally:
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                await artifact.aclose()
        except Exception:
            rows[0]["cleanup_failed"] = True
            stop = True
        if checkpoint:
            checkpoint(rows, finalized=True)
    return rows, stop or any(r["cleanup_failed"] for r in rows)
