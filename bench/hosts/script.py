"""The same-script study: one checked-in Playwright script that every host runs from the runner, and its report."""

import re
from statistics import median
from time import perf_counter

from playwright.async_api import Error as PlaywrightError

from agent import AbortStudy
from constants import ACTION_MS, MS, ROUNDTRIP_SAMPLES

# Steps are (what it does, how, selector). Each waits on its own element through Playwright's
# auto-wait, never a fixed pause, so the time measured is the host's and not ours. The grid id is
# read off the hosted site's reviews page (WebArena's Magento), not from Magento's documentation.
SCRIPTS = {
    344: (
        ("open the Marketing menu", "click", "#menu-magento-backend-marketing > a"),
        ("open All Reviews", "click", '#menu-magento-backend-marketing a:has-text("All Reviews")'),
        ("read the review count", "read", "#reviewGrid-total-count"),
    ),
}
COUNT = re.compile(r"\d+")
TIMED = ("handover_ms", "ready_ms", "script_ms", "roundtrip_ms")


async def _roundtrip(page, record):
    """Keep completed calls in the private journal, even if a later call fails before the median."""
    samples = []
    record["roundtrip_samples_ms"] = samples
    for _ in range(ROUNDTRIP_SAMPLES):
        start = perf_counter()
        await page.evaluate("0")
        samples.append((perf_counter() - start) * MS)
    return round(median(samples))


async def _steps(page, steps, record):
    """Run the steps in order. A step that cannot act, or a count that is not a number, fails the attempt."""
    text = None
    for number, (_, kind, selector) in enumerate(steps, 1):
        target = page.locator(selector).first
        try:
            if kind == "click":
                await target.click(timeout=ACTION_MS)
            else:
                text = (await target.inner_text(timeout=ACTION_MS)).strip()
        except PlaywrightError:
            record.update(failed_step=number, total_steps=len(steps), failed_reason="element not found in time")
            raise AbortStudy("step_failed") from None
    if not COUNT.fullmatch(text or ""):
        record.update(failed_step=len(steps), total_steps=len(steps), failed_reason="count is not a number")
        raise AbortStudy("step_failed")
    return int(text)


async def drive(page, http, env, model, prompt, record, first, endpoint=None):
    """The strategy for this study: round trip first, then the script on its own clock. No model call."""
    record["roundtrip_ms"] = await _roundtrip(page, record)
    start = perf_counter()
    try:
        count = await _steps(page, SCRIPTS[record["task"]], record)
    finally:
        record["script_ms"] = round((perf_counter() - start) * MS)
    return {"task_type": "RETRIEVE", "status": "SUCCESS", "retrieved_data": [count]}


def _median(rows, field):
    values = [r[field] for r in rows if r.get(field) is not None]
    return median(values) if values else None


def _host(rows, shared):
    """Medians only over rounds every host passed, so no host gains by failing the slow ones."""
    timed = [r for r in rows if (r["task"], r["round"]) in shared]
    costs = [r["usd"] for r in timed if r.get("usd")]
    return dict(
        attempts=len(rows),
        passed=sum(r["outcome"] == "pass" for r in rows),
        **{field: _median(timed, field) for field in TIMED},
        usd=median(c["subtotal"] for c in costs) if costs and None not in [c["subtotal"] for c in costs] else None,
        bill_ms=median(c["bill_ms"] for c in costs) if costs and None not in [c["bill_ms"] for c in costs] else None,
        partial=any(c["total"] is None for c in costs),
        builds=sorted({r["browser_build"] for r in rows if r.get("browser_build")}),
    )


def _error(row):
    keep = ("provider", "task", "round", "outcome", "phase", "failed_step", "total_steps", "failed_reason",
            "cleanup_failed")
    return {k: row[k] for k in keep if k in row}


def report(plan, rows):
    """Per host, in the order given and never ranked: passes, timings, cost, and what failed."""
    wins = [
        {(r["task"], r["round"]) for r in rows if r["provider"] == p and r["outcome"] == "pass"}
        for p in plan["providers"]
    ]
    shared = set.intersection(*wins) if wins else set()
    hosts = {p: _host([r for r in rows if r["provider"] == p], shared) for p in plan["providers"]}
    return dict(
        study="script",
        runner_region=plan.get("runner_region"),
        rates=plan["rates"],
        rounds=plan["rounds"],
        shared_rounds=len(shared),
        providers=hosts,
        errors=[_error(r) for r in rows if r["outcome"] != "pass" or r["cleanup_failed"]],
        tasks={},
    )
