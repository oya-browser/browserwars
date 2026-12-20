"""Create a reproducible blocked crossover schedule and calculate only matched comparisons."""

import random
import re
from datetime import UTC, datetime
from importlib.metadata import version
from ipaddress import ip_address
from statistics import median
from urllib.parse import urlsplit

from agent import GENERATE
from constants import (
    ARENA_DIGEST,
    ARENA_ORIGIN,
    DEFAULT_TIMEZONE,
    KEYS,
    MAX_CALLS,
    MAX_CHARS,
    MECHANISMS,
    MODEL_DEFAULT,
    PACIFIC_TIMEZONE,
    ROOT,
    STAGEHAND,
    STARTUP_TIMEOUT,
    TIMEOUT,
    VIEWPORT,
    WORKFLOW_REV,
)
from costs import rates
from fixture import external_fields, fixture_mode
import native
from constants import NATIVE_MECHANISMS, OYA_PROD_ORIGIN, RUNNER_REGION, oya_origin
import script
from paired import cloud_report, expand, report
from workload import digest

PACKAGES = (
    "oya-browser",
    "browser-use-sdk",
    "browserbase",
    "steel-sdk",
    "kernel",
    "anchorbrowser",
    "playwright",
    "webarena-verified",
    "httpx",
    "python-dotenv",
)
# step_failed: the same-script study's script could not act. A counted failure, not a broken run.
VALID = {"pass", "fail", "timeout", "call_limit", "extraction_failed", "step_failed"}
PERCENT = 100


def missing(env, providers, study="baseline"):
    """Check presence without exposing even partial credentials. The same-script study calls no model."""
    model = [] if study == "script" else ["GEMINI_API_KEY"]
    required = [*model, *external_fields(env), *(name for p in providers for name in KEYS[p])]
    return [key for key in required if not env.get(key, "").strip()]


def origin_of(env):
    """Require one remote test origin without credentials, arbitrary paths or local aliases."""
    if not external_fields(env):
        return ARENA_ORIGIN
    origin = env.get("WEBARENA_URL", "").rstrip("/")
    parts = urlsplit(origin)
    host = parts.hostname or ""
    if parts.scheme != "https" or origin != f"https://{parts.netloc}" or parts.username is not None:
        raise ValueError("Expected a bare HTTPS origin.")
    try:
        private = not ip_address(host).is_global
    except ValueError:
        private = "." not in host or host.endswith((".localhost", ".local", ".internal"))
    if (
        private
        or not host
        or not re.fullmatch(r"[a-z0-9.-]+(?::[0-9]+)?", parts.netloc)
        or parts.port in (0, 443)
    ):
        raise ValueError("A cloud-reachable fixture is required.")
    return origin


def validate_live(env, providers, study="baseline"):
    """Fail before the first billable API call if the experiment is underspecified."""
    if missing(env, providers, study):
        raise ValueError("Incomplete .env")
    origin_of(env)
    if env.get("BENCH_REGION") and not re.fullmatch(r"[a-z0-9-]{2,32}", env["BENCH_REGION"]):
        raise ValueError("Invalid region")
    if fixture_mode(env) in {"docker", "hosted"}:
        return
    if not re.fullmatch("sha256:[a-f0-9]{64}", env["WEBARENA_IMAGE"]):
        raise ValueError("Invalid image digest")
    if not re.fullmatch(r"[^:\s]+:[^\r\n]+", env["WEBARENA_ADMIN_LOGIN"]):
        raise ValueError("Invalid WebArena fixture login")


def schedule(providers, task_ids, rounds, seed):
    """Block by task and repetition. Rotate a seeded permutation to balance first position."""
    rng = random.Random(seed)
    jobs = []
    for task in task_ids:
        group = list(providers)
        for i in range(rounds):
            if i % len(group) == 0:
                rng.shuffle(group)
            offset = i % len(group)
            for host in group[offset:] + group[:offset]:
                jobs.append({"task": task, "round": i + 1, "provider": host})
    return jobs


def revision():
    """Bind the sidecars and their pinned Node dependencies to the same public evidence."""
    paths = [*ROOT.glob("*.py"), ROOT / "stagehand.mjs", ROOT / "kernel.js", ROOT / "package-lock.json"]
    return digest({p.name: p.read_text() for p in paths})


def manifest(args, env, cases, dataset_hash):
    """Fingerprint code, data and protocol. Never include the secrets, URL or customer pages."""
    timezone = env.get("BENCH_TIMEZONE", DEFAULT_TIMEZONE)
    if timezone not in {DEFAULT_TIMEZONE, PACIFIC_TIMEZONE}:
        raise ValueError("Unsupported benchmark timezone")
    model = env.get("GEMINI_MODEL") or MODEL_DEFAULT
    if not re.fullmatch(r"gemini-[a-z0-9.-]{1,60}", model):
        raise ValueError("Invalid model ID")
    jobs = schedule(args.providers, args.tasks, args.rounds, args.seed)
    mode = fixture_mode(env)
    auto = mode == "docker"
    image = ARENA_DIGEST if auto else env.get("WEBARENA_IMAGE", "")
    if image and not re.fullmatch("sha256:[a-f0-9]{64}", image):
        raise ValueError("Invalid image digest")
    plan = {
        "protocol": "browserwars-hosts/3",
        "study": getattr(args, "study", "baseline"),
        "day": datetime.now(UTC).date().isoformat(),
        "rates": rates(args.providers),
        "fixture_mode": mode,
        "transport": "CDP relay to runner Docker" if auto else "external HTTPS",
        "image_digest": image,
        "region_status": "operator-declared" if env.get("BENCH_REGION") else "unverified",
        # Recorded so a run against a local or dev Oya server can never pass for a production result.
        "oya_origin": oya_origin(env),
        "model": model,
        "generation": GENERATE,
        "providers": args.providers,
        "rounds": args.rounds,
        "seed": args.seed,
        "viewport": VIEWPORT,
        "timezone": timezone,
        "locale": "en-US",
        "timeout_s": TIMEOUT,
        "startup_timeout_s": STARTUP_TIMEOUT,
        "max_calls": MAX_CALLS,
        "observation_chars": MAX_CHARS,
        "schedule": jobs,
        "origin_hash": digest(ARENA_ORIGIN if auto else env.get("WEBARENA_URL", "").rstrip("/")),
        "fixture_hash": digest(image),
        "dataset_hash": dataset_hash,
        "declared_region_hash": digest(env.get("BENCH_REGION", "")),
        "prompts": {str(t): digest(cases[t]) for t in args.tasks},
        "versions": {package: version(package) for package in PACKAGES},
        "code_hash": revision(),
        "lock_hash": digest((ROOT / "uv.lock").read_text()),
    }

    if plan["study"] == "reuse":
        plan.update(
            schedule=expand(jobs, args.seed),
            mechanisms=MECHANISMS,
            workflow_rev=WORKFLOW_REV,
            stagehand=STAGEHAND,
        )
    if plan["study"] == "script":
        runner = env.get("BENCH_RUNNER_REGION", "")
        if runner and not RUNNER_REGION.fullmatch(runner):
            raise ValueError("Invalid runner region")
        plan.update(model=None, generation=None, max_calls=0, runner_region=runner or None)
    if plan["study"] == "native":
        plan.update(schedule=native.expand(jobs), mechanisms=NATIVE_MECHANISMS, workflow_rev=WORKFLOW_REV,
                    stagehand=STAGEHAND)
    if mode == "hosted":
        plan.update(transport="Hosted WebArena · Direct HTTPS", origin=origin_of(env))
    return {**plan, "plan_hash": digest(plan)}


def exclusions(plan, rows):
    """An incomplete or mismatched block is diagnostic only. No replacement attempts."""
    flags = []
    if plan.get("region_status") == "unverified":
        flags.append("unverified provider regions")
    observed = [{k: r[k] for k in ("provider", "round", "task")} for r in rows]
    if observed != plan["schedule"]:
        flags.append("incomplete schedule")
    if any(r["outcome"] not in VALID or r["cleanup_failed"] for r in rows):
        flags.append("infrastructure or grading failure")
    if any(not r["usage_complete"] for r in rows):
        flags.append("missing usage")
    # A script run has no model, so there is no model version to match.
    fields = ("browser_build", "start_hash") if plan.get("study") == "script" else ("browser_build", "model_version", "start_hash")
    for field in fields:
        values = {r.get(field) for r in rows}
        if len(values) != 1 or None in values:
            flags.append("missing or different " + field)
    return flags


def _metrics(rows, shared):
    passed = sum(r["outcome"] == "pass" for r in rows)
    measured = rows and all(r["usage_complete"] for r in rows)
    latency = [r["completion_ms"] for r in rows if (r["task"], r["round"]) in shared]
    startup = [r["startup_ms"] for r in rows if (r["task"], r["round"]) in shared]
    inputs = sum(r["input"] for r in rows) if measured else None
    outputs = sum(r["output"] for r in rows) if measured else None
    return {
        "attempts": len(rows),
        "passed": passed,
        "success_pct": PERCENT * passed / len(rows) if rows else None,
        "input_tokens": inputs,
        "output_tokens": outputs,
        "tokens_per_success": (inputs + outputs) / passed if measured and passed else None,
        "startup_ms": median(startup) if startup else None,
        "matched_successes": len(latency),
        "completion_ms": median(latency) if latency else None,
        "total_tokens": inputs + outputs if measured else None,
    }


def _baseline(plan, rows):
    """Count failed attempts in spend and compare timing on jointly successful task pairs."""
    wins = [
        {(r["task"], r["round"]) for r in rows if r["provider"] == p and r["outcome"] == "pass"}
        for p in plan["providers"]
    ]
    shared = set.intersection(*wins)

    def scores(group):
        return {p: _metrics([r for r in group if r["provider"] == p], shared) for p in plan["providers"]}

    ids = dict.fromkeys(job["task"] for job in plan["schedule"])
    errors = [
        {k: r[k] for k in ("provider", "task", "round", "outcome", "cleanup_failed")}
        for r in rows
        if r["outcome"] != "pass" or r["cleanup_failed"]
    ]
    return {
        "exclusions": exclusions(plan, rows),
        "errors": errors,
        "providers": scores(rows),
        "tasks": {str(t): scores([r for r in rows if r["task"] == t]) for t in ids},
    }


def summarize(plan, rows):
    """Apply the same cost policy to baseline and repeat arms."""
    if plan.get("study") == "native":
        # No cost report: this study ranks neither speed nor spend.
        return native.report(plan, rows)
    if plan.get("study") == "script":
        return dict(script.report(plan, rows), exclusions=exclusions(plan, rows))
    result = report(plan, rows) if plan.get("study") == "reuse" else _baseline(plan, rows)
    return cloud_report(result, plan, rows) if "rates" in plan else result
