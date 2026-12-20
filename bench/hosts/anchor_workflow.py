"""Convert one finished Anchor demonstration and run only the resulting owned Automation Task."""

import asyncio
import base64
import json
from uuid import uuid4

import anchorbrowser

from agent import AbortStudy
from constants import POLL_INTERVAL


def _fields(response):
    """Handle both SDK envelopes without logging outputs, task code or provider errors."""
    raw = response.model_dump(by_alias=True, warnings=False)
    return raw["data"] if isinstance(raw.get("data"), dict) else raw


def _identifier(value):
    if not value:
        raise AbortStudy("missing_identifier")
    return str(value)


def _segments(code):
    """Read the documented workflow graph as data. Never execute provider-generated code locally."""
    if not isinstance(code, str):
        return None
    try:
        document = json.loads(base64.b64decode(code, validate=True))
    except (ValueError, RecursionError):
        return None
    parts = document.get("segments") if isinstance(document, dict) else None
    if not isinstance(parts, list) or not parts or not all(isinstance(p, dict) for p in parts):
        return None
    return parts


def planned_agents(code):
    """Count planned AI segments separately from runtime model calls. Unknown formats stay unknown."""
    parts = _segments(code)
    if not parts:
        return None
    agents = 0
    for part in parts:
        kind, script = part.get("type"), part.get("deterministic")
        if kind not in ("agent", "logic", "network", "ui"):
            return None
        if kind == "agent" or not (isinstance(script, str) and script.strip()):
            if kind == "logic":
                return None
            agents += 1
    return agents


class AnchorWorkflow:
    """Keep the private session, task and version bindings in memory for one isolated pair."""

    def __init__(self, client):
        self.client = client
        self.name = "bw_" + uuid4().hex
        self.first_session = None
        self.replay_session = None
        self.task_id = None
        self.version = None

    async def generate(self, instruction):
        """Use the actual finished first session, never an unrelated prompt-only replacement."""
        response = await self.client.tasks.generate_task(
            task_name=self.name, task_prompt=instruction, browser_session_id=_identifier(self.first_session),
            async_=True, human_intervention=False, extra_body={"ai_fallback_enabled": False},
        )
        data = _fields(response)
        self.task_id = _identifier(data.get("taskId") or data.get("id"))
        await self._wait_ready()

    async def _wait_ready(self):
        while True:
            state = _fields(await self.client.tasks.get_task_generation_status(self.task_id))
            if state.get("status") == "ready":
                return
            if state.get("status") not in ("generating", "waiting-for-session"):
                raise AbortStudy("generation_failed")
            await asyncio.sleep(POLL_INTERVAL)

    async def _owned(self):
        task = _fields(await self.client.tasks_legacy.get_task(self.task_id))
        if str(task.get("id")) != self.task_id or task.get("name") != self.name or task.get("deleted"):
            raise AbortStudy("unconfirmed_owner")
        return task

    async def configure(self):
        """Read back fallback before submitting any replay. It is a task setting, not a run option."""
        info = await self._owned()
        if info.get("aiFallbackEnabled") is not False:
            await self.client.tasks_legacy.update_task(self.task_id, extra_body={"ai_fallback_enabled": False})
            info = await self._owned()
        if info.get("aiFallbackEnabled") is not False:
            raise AbortStudy("fallback_unconfirmed")
        return await self._inspect()

    async def _inspect(self):
        version = _fields(await self.client.tasks_legacy.get_latest_task_version(self.task_id))
        parent = version.get("taskId") or version.get("task_id")
        if parent and str(parent) != self.task_id:
            raise AbortStudy("wrong_version")
        self.version = _identifier(version.get("id"))
        return planned_agents(version.get("code"))

    async def replay(self, session_id, row):
        """Supplying our own fresh session prevents Anchor retries and keeps it open for grading."""
        if not self.version or not self.task_id or self.replay_session:
            raise AbortStudy("unavailable_workflow")
        if not self.first_session or not session_id or session_id == self.first_session:
            raise AbortStudy("anchor_session")
        self.replay_session = session_id
        response = await self.client.tasks.run_task(
            self.task_id, input_params={}, session_id=session_id, cleanup_sessions=False,
            extra_body={"version_id": self.version},
        )
        data = _fields(response)
        run_id = _identifier(data.get("run_id") or data.get("runId") or data.get("id"))
        row["replay"] = "submitted"
        await self._result(run_id, session_id, row)

    async def _result(self, run_id, session_id, row):
        while True:
            status = _fields(await self.client.tasks.get_task_run_status(run_id))
            if (status.get("run_id") or status.get("runId")) != run_id:
                raise AbortStudy("anchor_run")
            if status.get("status") not in ("running", "queued"):
                break
            await asyncio.sleep(POLL_INTERVAL)
        if (status.get("session_id") or status.get("sessionId")) != session_id:
            raise AbortStudy("anchor_session")
        row["session_verified"] = True
        # The task's output is user-defined. A number in result cannot attest to vendor usage.
        calls = status.get("model_calls")
        row["replay_model_calls"] = calls if type(calls) is int and calls >= 0 else None
        if status.get("status") != "success":
            raise AbortStudy("replay_failed")
        row["replay"] = "completed"

    async def agent_steps(self):
        """Read Anchor's independent per-session agent counter. Steps and model calls are distinct."""
        if not self.replay_session:
            return None
        try:
            response = _fields(await self.client.sessions.get_session(self.replay_session))
        except anchorbrowser.APIError:
            return None
        steps = response.get("steps")
        if response.get("session_id") == self.replay_session and type(steps) is int and steps >= 0:
            return steps
        return None

    async def remove(self):
        """Soft-delete only the task whose returned ID and unique generated name both match."""
        await self._owned()
        response = await self.client.tasks_legacy.delete_task(self.task_id)
        if _fields(response).get("success") is not True:
            raise AbortStudy("cleanup_unconfirmed")
