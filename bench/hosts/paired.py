"""Block by host, task and repetition so an optimized run has its own fresh control."""

import random
from statistics import median

from constants import ARMS, MECHANISMS, USD_PRECISION
from costs import totals


def expand(jobs, seed):
    """Randomize the order of the two fresh follow-up sessions after learning."""
    rng = random.Random(seed)
    return [dict(job, arm=arm) for job in jobs for arm in (ARMS[0], *rng.sample(ARMS[1:], len(ARMS) - 1))]


def _pair(group):
    by_arm = {r["arm"]: r for r in group}
    if by_arm.keys() != set(ARMS):
        return None
    first, fresh, opt = (by_arm[a] for a in ARMS)
    if any(r["outcome"] != "pass" or not r["usage_complete"] or r["cleanup_failed"] for r in group):
        return None
    if (
        (first["provider"] == "oya" and opt.get("pacing") != "performance")
        or first.get("artifact") != "saved"
        or opt.get("replay") not in {"completed", "hit"}
        or opt.get("fallback") is not False
    ):
        return None
    for key in ("start_hash", "model_version", "browser_build"):
        if not first.get(key) or any(r.get(key) != first[key] for r in group):
            return None
    if not opt["completion_ms"] or not fresh["completion_ms"]:
        return None
    control = totals([first, fresh])
    optimized = totals([first, opt])
    saved = pct = None
    if control["total"] and optimized["total"] is not None:
        saved = round(control["total"] - optimized["total"], USD_PRECISION)
        pct = 100 * saved / control["total"]
    return dict(
        hosting_saved_usd=round(control["hosting"] - optimized["hosting"], USD_PRECISION)
        if None not in (control["hosting"], optimized["hosting"])
        else None,
        fresh_tokens=fresh["input"] + fresh["output"],
        optimized_tokens=opt["input"] + opt["output"],
        task=first["task"],
        round=first["round"],
        speedup=fresh["completion_ms"] / opt["completion_ms"],
        net_ms=fresh["completion_ms"] - opt["completion_ms"] - first["conversion_ms"],
        fresh_usd=control,
        optimized_usd=optimized,
        savings_usd=saved,
        savings_pct=pct,
    )


def _provider(name, group):
    by_key = {}
    for r in group:
        by_key.setdefault((r["task"], r["round"]), []).append(r)
    pairs = [pair for block in by_key.values() if (pair := _pair(block))]
    return dict(
        mechanism=MECHANISMS[name],
        blocks=len(by_key),
        saved=sum(r.get("artifact") == "saved" for r in group),
        completed=sum(r.get("replay") in {"completed", "hit"} for r in group),
        cache_hits=sum(r.get("replay") == "hit" for r in group) if name == "browserbase" else None,
        cache_misses=sum(r.get("replay") == "miss" for r in group) if name == "browserbase" else None,
        failures=sum(r["outcome"] != "pass" and not r.get("skipped") for r in group),
        skipped=sum(bool(r.get("skipped")) for r in group),
        fallback=sum(r.get("fallback") is True for r in group),
        matched=len(pairs),
        speedup=median(p["speedup"] for p in pairs) if pairs else None,
        pairs=pairs,
    )


def report(plan, rows):
    """Retain unsupported and failed blocks in coverage, never turn a cache miss into a speedup."""
    exclusions = []
    if plan["region_status"] == "unverified":
        exclusions.append("unverified provider regions")
    if len(rows) != len(plan["schedule"]):
        exclusions.append("incomplete schedule")
    if any(r["cleanup_failed"] or not r.get("usage_complete") for r in rows):
        exclusions.append("cleanup or usage incomplete")
    providers = {
        name: _provider(name, [r for r in rows if r["provider"] == name]) for name in plan["providers"]
    }
    if any(p["matched"] != p["blocks"] for p in providers.values()):
        exclusions.append("unsuccessful or unmatched blocks")
    return dict(exclusions=exclusions, providers=providers, tasks={}, errors=[])


def cloud_report(report, plan, rows):
    """Expose attempted spend separately from paired costs so the learning run counts once."""
    cloud = {}
    fields = (
        "task",
        "round",
        "arm",
        "outcome",
        "startup_ms",
        "completion_ms",
        "cloud_ms",
        "active_ms",
        "input",
        "output",
        "cached",
        "model_version",
        "extraction_ms",
        "extraction_input",
        "extraction_output",
        "artifact",
        "conversion_ms",
        "action_count",
        "replay",
        "fallback",
        "usd",
        "cleanup_failed",
        "pacing",
        "replay_request_ms",
        "replay_timings",
        "failed_step",
        "failed_action",
        "failure_reason",
        "sdk_status",
    )
    for name in plan["providers"]:
        group = [r for r in rows if r["provider"] == name and not r.get("skipped")]
        passed = sum(r["outcome"] == "pass" for r in group)
        attempts = [{k: r[k] for k in fields if k in r} for r in rows if r["provider"] == name]
        cloud[name] = dict(spend=totals(group), per_success=totals(group, passed), attempts=attempts)
    return dict(report, cloud=cloud, rates=plan["rates"])
