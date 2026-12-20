"""Score the vendor's own agent on the prepared page, then replay saved workflows where verifiable."""

import asyncio
import json
import os
import sys
import tempfile
from contextlib import AsyncExitStack
from http import HTTPStatus
from uuid import uuid4

import oya_browser

import anchor_native
from adapters import readiness
from agent import AbortStudy
from constants import (
    ARENA_ORIGIN,
    NATIVE_ARMS,
    NATIVE_MECHANISMS,
    NATIVE_FIRST_ONLY,
    ROOT,
    SETTLE_SECONDS,
    WORKFLOW_PY,
    oya_origin,
)
from oya_replay import submit
from recording import extract

# Counters a vendor's own runner may report. Anything else on its output could be page text.
COUNTERS = ("steps", "calls", "input", "output")
BRIDGES = {
    "browser-use": (WORKFLOW_PY, ROOT / "workflow_native.py"),
    "browserbase": ("node", ROOT / "stagehand_native.mjs"),
}
# Oya's own endpoints that reach a model. A replay that calls one is not a model-free replay.
OYA_MODEL_PATHS = ("/ask", "/chat", "/extract", "/answer", "/recover")
STAY = " Work on the page that is already open. Do not open a new tab. Stop when the answer is visible."
# workflow-use refuses a workflow that does not end with its extract action, so its agent is asked to use it.
READ = {"browser-use": " Before you finish, use the extract action on that page to read the answer."}


def _counters(line):
    """Keep only whitelisted non-negative integers from a vendor runner's last output line."""
    try:
        data = json.loads(line)
    except ValueError:
        raise AbortStudy("bridge_output") from None
    if not isinstance(data, dict):
        raise AbortStudy("bridge_output")
    return {k: data[k] for k in COUNTERS if type(data.get(k)) is int and data[k] >= 0}


async def _bridge(name, data):
    """Run a vendor's own generator or runner in its own process. The model key travels on stdin, never in env."""
    with tempfile.TemporaryDirectory() as scratch:
        process = await asyncio.create_subprocess_exec(
            *BRIDGES[name],
            cwd=ROOT if name == "browserbase" else scratch,
            env=dict(PATH=os.environ["PATH"], HOME=scratch, ANONYMIZED_TELEMETRY="false", PYTHON_DOTENV_DISABLED="1"),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            out, _ = await process.communicate(json.dumps(data).encode())
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
    lines = out.decode(errors="replace").strip().splitlines()
    return process.returncode, _counters(lines[-1]) if lines else {}


def _tokens(row, prefix, counted):
    """A count the vendor did not report stays unmeasured. It is never shown as zero."""
    row.update({f"{prefix}_input": counted.get("input"), f"{prefix}_output": counted.get("output")})


async def _model_session(client, session):
    """SDK 0.3.2 needs only the owned ID for ask and save. Borrowed lanes still need SDK attachment."""
    if session.provider == "oya-cloud" and not session.reused:
        return oya_browser.AsyncBrowser(client._http, {"id": session.id})
    return await client.browser.get(session.id)


class NativeArtifact(AsyncExitStack):
    """One vendor-made artifact for one task: generated on the first session, replayed on a fresh one."""

    saved = False

    async def generate(self, page, endpoint, row, env, task, model):
        """Let the vendor's own agent do the task on the prepared page and keep what it saves."""
        self.name, self.key = row["provider"], "bw-" + uuid4().hex
        self.model = dict(model=model, key=env["GEMINI_API_KEY"])
        self.start = env.get("WEBARENA_URL", ARENA_ORIGIN) + "/admin"
        await {"oya": self._oya_generate}.get(self.name, self._bridge_generate)(page, endpoint, row, env, task)
        self.saved = True

    async def _oya_generate(self, page, endpoint, row, env, task):
        model = dict(provider="gemini", name=self.model["model"], api_key=self.model["key"])
        client = await self.enter_async_context(
            oya_browser.AsyncOya(api_key=env["OYA_API_KEY"], base_url=oya_origin(env), model=model)
        )
        session = await _model_session(client, endpoint.oya_session)
        await session.ask(task + STAY)
        self.push_async_callback(_forget, client.playbooks, self.key)
        self.count = (await session.to_playbook(self.key)).get("steps")
        if type(self.count) is not int or self.count < 1:
            raise AbortStudy("generation_failed")
        # Newer SDKs keep the server's token count for the run; older ones leave it unmeasured.
        _tokens(row, "generate", getattr(session, "last_usage", None) or {})
        row["action_count"] = self.count

    async def _bridge_generate(self, page, endpoint, row, env, task):
        self.dir = self.enter_context(tempfile.TemporaryDirectory())
        self.task = task + STAY + READ.get(self.name, "")
        code, counted = await self._vendor("generate", page, endpoint, self.task)
        if code:
            raise AbortStudy("generation_failed")
        row["action_count"] = counted.get("steps")
        _tokens(row, "generate", counted)

    async def _vendor(self, mode, page, endpoint, task):
        if self.name == "browser-use":
            endpoint = await endpoint.reconnect()
        data = dict(self.model, mode=mode, cdp=endpoint.url, headers=endpoint.headers, url=page.url)
        return await _bridge(self.name, dict(data, dir=self.dir, task=task, start=self.start, delay=SETTLE_SECONDS))

    async def replay(self, page, endpoint, row):
        """Run the vendor's own replay. Any model call during it means the replay was not deterministic."""
        row["replay"] = "attempted"
        calls, counted = await {"oya": self._oya_replay}.get(self.name, self._bridge_replay)(page, endpoint, row)
        _tokens(row, "replay", counted)
        calls = _verified_calls(self.name, calls, row)
        row["replay_model_calls"] = calls
        if reason := _call_failure(calls):
            raise AbortStudy(reason)
        row["replay"] = "completed"

    async def _oya_replay(self, page, endpoint, row):
        before = len(endpoint.oya_calls)
        await submit(endpoint.oya_session, page, self.key, self.count, row)
        calls = sum(path.endswith(OYA_MODEL_PATHS) for path in endpoint.oya_calls[before:])
        return calls, dict(input=0, output=0) if not calls else {}

    async def _bridge_replay(self, page, endpoint, row):
        code, counted = await self._vendor("replay", page, endpoint, self.task)
        if code:
            raise AbortStudy("cache_miss" if code == 2 else "replay_failed")
        return counted.get("calls"), counted


async def _forget(playbooks, key):
    """Remove the vendor-made playbook. One that was never saved is already gone."""
    try:
        await playbooks.remove(key)
    except oya_browser.OyaError as exc:
        if exc.status != HTTPStatus.NOT_FOUND:
            raise


def strategy(artifact):
    """Navigation is the vendor's. The final read is the same Gemini extraction on every arm."""

    async def drive(page, http, env, model, prompt, row, first, endpoint):
        if row["provider"] == "anchor":
            await anchor_native.navigate(page, endpoint, row, prompt.split("Final answer:")[0] + STAY, model)
        elif row["arm"] == "generate":
            await artifact.generate(page, endpoint, row, env, prompt.split("Final answer:")[0], model)
        else:
            await artifact.replay(page, endpoint, row)
        return await extract(page, http, env, model, prompt, row)

    return drive


def _skip(job, reason, plan):
    return dict(job, skipped=True, outcome=reason, usage_complete=False, cleanup_failed=False,
                prompt_hash=plan["prompts"][str(job["task"])])


def _state(job, rows):
    """Why a job runs no session, if it does not."""
    if job["provider"] not in NATIVE_MECHANISMS:
        return "not_offered"
    if job["arm"] == "replay" and job["provider"] in NATIVE_FIRST_ONLY:
        return "not_measured"
    if readiness(job["provider"]) == "Unavailable":
        return "unavailable"
    if job["arm"] == "replay" and rows[0].get("artifact") != "saved":
        return "no_artifact"
    return None


async def block(jobs, attempt, pw, http, env, plan, prompt, judge, *, checkpoint=None):
    """Generate, then replay on a fresh session. A failed arm is a counted failure and never retried."""
    rows, artifact = [], NativeArtifact()
    try:
        for job in jobs:
            reason = _state(job, rows)
            if reason:
                rows.append(_skip(job, reason, plan))
                continue
            options = {"checkpoint": checkpoint} if checkpoint and job["provider"] in NATIVE_FIRST_ONLY else {}
            row = await attempt(job, pw, http, env, plan, prompt, judge, strategy(artifact), **options)
            rows.append(row)
            if job["arm"] == "generate" and job["provider"] not in NATIVE_FIRST_ONLY:
                made = artifact.saved and row["outcome"] == "pass"
                row["artifact"] = "saved" if made else "generation_failed"
            if checkpoint:
                checkpoint(rows)
            # First-run-only providers still journal their skipped replay. It cannot start a session.
            if row["cleanup_failed"] and job["provider"] not in NATIVE_FIRST_ONLY:
                if job["arm"] == "generate" and len(jobs) == len(NATIVE_ARMS):
                    rows.append(_skip(jobs[-1], "cleanup_failed", plan))
                break
    finally:
        try:
            await artifact.aclose()
        except Exception:
            if rows:
                rows[0]["cleanup_failed"] = True
            else:
                print("Native artifact cleanup unconfirmed. Check the provider before another run.", file=sys.stderr)
        if checkpoint and rows:
            checkpoint(rows, finalized=True)
    return rows, any(r["cleanup_failed"] or _invalid_first_run(r) for r in rows)


def _invalid_first_run(row):
    """An integration or infrastructure failure must stop further billing, never score as a miss."""
    if row["provider"] not in NATIVE_FIRST_ONLY or row["arm"] != "generate":
        return False
    if row.get("skipped") and row["outcome"] == "not_measured":
        return False  # An archived run from before the integration.
    return row["outcome"] not in {"pass", "fail", "timeout", "generation_failed", "extraction_failed"}


def expand(jobs):
    """Preserve both journal slots, including providers that cannot perform a measured replay."""
    return [dict(job, arm=arm) for job in jobs for arm in NATIVE_ARMS]


def _verified_calls(provider, calls, row):
    """Stagehand infers zero from a cache hit. Its token metrics must confirm that inference."""
    if type(calls) is not int or calls < 0:
        return None
    if provider == "browserbase" and calls == 0:
        tokens = row.get("replay_input"), row.get("replay_output")
        if any(type(n) is not int or n != 0 for n in tokens):
            return None
    return calls


def _call_failure(calls):
    """Keep an unverified counter separate from an observed navigation model call."""
    if calls is None:
        return "replay_unmeasured"
    return "replay_used_model" if calls else None


def _scored_replay(first, second):
    """Keep the journal intact. Recheck the saved workflow and navigation evidence before credit."""
    if second["outcome"] != "pass":
        return second
    if first["outcome"] != "pass" or first.get("artifact") != "saved":
        return dict(second, outcome="no_artifact")
    graded = second.get("replay") == "completed" and second.get("phase") == "grade"
    if not graded or second.get("skipped") or second.get("fallback"):
        return dict(second, outcome="unconfirmed_replay")
    calls = _verified_calls(second["provider"], second.get("replay_model_calls"), second)
    reason = _call_failure(calls)
    return dict(second, outcome=reason, replay_model_calls=calls) if reason else second


def paired_attempts(rows):
    """Join matching journal slots, including explicit skips. An absent slot makes the result incomplete."""
    pairs = {}
    for row in rows:
        key = row["provider"], row["task"], row["round"]
        arms = pairs.setdefault(key, {})
        if row["arm"] not in NATIVE_ARMS or row["arm"] in arms:
            raise ValueError("Unexpected or duplicate native arm")
        arms[row["arm"]] = row
    for arms in pairs.values():
        if len(arms) != len(NATIVE_ARMS):
            raise ValueError("Missing native arm")
        first, second = arms["generate"], arms["replay"]
        prompt = first.get("prompt_hash")
        if not isinstance(prompt, str) or not prompt.strip() or prompt != second.get("prompt_hash"):
            raise ValueError("Mismatched native prompts")
        yield first, _scored_replay(first, second)


def eligible_replays(rows):
    """Every first-run pass supplies one N+1 opportunity, even if saving the workflow failed."""
    return [second for first, second in paired_attempts(rows) if first["outcome"] == "pass"]


def _host(rows):
    made = [r for r in rows if r["arm"] == "generate"]
    played = eligible_replays(rows)
    first_only = rows[0]["provider"] in NATIVE_FIRST_ONLY
    return dict(
        mechanism=NATIVE_MECHANISMS.get(rows[0]["provider"]),
        generated=None if first_only else sum(r.get("artifact") == "saved" for r in made),
        eligible=len(played),
        replayed=None if first_only or not played else sum(r["outcome"] == "pass" for r in played),
        blocks=len(made),
        attempts=rows,
    )


def report(plan, rows):
    """Replay success per host. Never pooled with the reuse study, and never a speed or cost ranking."""
    if "prompts" in plan and any(plan["prompts"].get(str(r["task"])) != r.get("prompt_hash") for r in rows):
        raise ValueError("Native prompt differs from the plan")
    names = list(dict.fromkeys(r["provider"] for r in rows))
    hosts = {n: _host([r for r in rows if r["provider"] == n]) for n in names}
    exclusions = []
    if any(_invalid_first_run(r) or r.get("cleanup_failed") for r in rows):
        exclusions.append("infrastructure or cleanup failure")
    return dict(study="native", exclusions=exclusions, errors=[], tasks={}, providers={}, native=hosts)
