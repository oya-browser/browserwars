"""Provider-specific reuse. Only the fresh cloud session gets a credential, never the recorded artifact."""

import asyncio
import json
import os
import re
import shutil
import tempfile
from contextlib import AsyncExitStack
from http import HTTPStatus
from uuid import uuid4

import oya_browser

from agent import AbortStudy
from oya_replay import submit
from constants import (
    ARENA_ORIGIN,
    ACTION_MS,
    MECHANISMS,
    MS,
    ROOT,
    SETTLE_SECONDS,
    STAGEHAND,
    TIMEOUT,
    WORKFLOW_PY,
    WORKFLOW_REV,
    oya_origin,
)


def readiness(name):
    """Expose missing optional runtimes before a billable first prompt."""
    try:
        if name == "browserbase":
            descriptor = ROOT / "node_modules/@browserbasehq/stagehand/package.json"
            if not shutil.which("node") or json.loads(descriptor.read_text())["version"] != STAGEHAND:
                return "Unavailable"
        if name == "browser-use":
            head = ROOT / ".workflow-use/.git/HEAD"
            if not WORKFLOW_PY.is_file() or head.read_text().strip() != WORKFLOW_REV:
                return "Unavailable"
    except (OSError, KeyError, ValueError):
        return "Unavailable"
    return "Ready" if name in MECHANISMS else "Unavailable"


async def _bridge(name, data):
    command = {
        "browser-use": (WORKFLOW_PY, ROOT / "workflow_bridge.py"),
        "browserbase": ("node", ROOT / "stagehand.mjs"),
    }[name]
    with tempfile.TemporaryDirectory() as scratch:
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=scratch,
            env=dict(
                PATH=os.environ["PATH"],
                HOME=scratch,
                ANONYMIZED_TELEMETRY="false",
                PYTHON_DOTENV_DISABLED="1",
                BROWSER_USE_DISABLE_EXTENSIONS="true",
            ),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            await process.communicate(json.dumps(data).encode())
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
    if process.returncode:
        miss = name == "browserbase" and process.returncode == 2
        raise AbortStudy("cache_miss" if miss else "adapter_error")


def _workflow(step):
    value = step["value"]
    fields = {
        "click": dict(type="click"),
        "fill": dict(type="input", value=value),
        "enter": dict(type="key_press", key="Enter"),
        "select": dict(type="select_change", selectedText=value, selectedValue=value),
    }
    return dict(cssSelector="xpath=" + step["xpath"], **fields[step["action"]])


def _stagehand(step):
    method = {"click": "click", "fill": "fill", "enter": "press", "select": "selectOption"}[step["action"]]
    args = [] if method == "click" else ["Enter" if method == "press" else step["value"]]
    return dict(selector="xpath=" + step["xpath"], method=method, arguments=args, description=step["name"])


def _classic(step):
    fields = {
        "click": dict(action="click"),
        "fill": dict(action="type", text=step["value"]),
        "select": dict(action="select_option", option=step["value"]),
    }
    if step["action"] == "enter":
        return dict(action="press_key", key="Enter")
    return dict(el=step["el"], **fields[step["action"]])


def _failure(exc, row):
    # SDK messages can contain DOM text or URLs. Preserve only bounded structural evidence.
    if type(exc.status) is int:
        row["sdk_status"] = exc.status
    message = str(exc)
    step = re.search(
        r"Step ([0-9]{1,3}) of [0-9]{1,3} \((click|type|press_key|select_option)\) failed:", message
    )
    if step:
        row.update(failed_step=int(step[1]), failed_action=step[2])
    # Since Oya 0.3.0 the replay runs as Playwright in this process and names only the step.
    broke = re.search(r"^Replay broke at step ([0-9]{1,3}) of [0-9]{1,3}:", message)
    if broke:
        row["failed_step"] = int(broke[1])
    for label, token in {
        "missing_target": "no element matching",
        "detached_frame": "frame is detached",
        "timeout": "timed out",
        "blocked": "not actionable",
    }.items():
        if token in message.lower():
            row["failure_reason"] = label
            break


async def _play(session, page, name, count, row):
    try:
        await submit(session, page, name, count, row)
    except oya_browser.OyaError as exc:
        _failure(exc, row)
        if exc.status == HTTPStatus.CONFLICT and "tab" in str(exc).lower():
            raise AbortStudy("tab_mismatch") from None
        if exc.status == HTTPStatus.NOT_FOUND:
            raise AbortStudy("guarded_replay_unavailable") from None
        raise AbortStudy("playbook_failed") from None



class Artifact(AsyncExitStack):
    """Own one short-lived, post-grade artifact for one task and repetition."""

    async def save(self, steps, row, env, prompt):
        """Import only validated actions. A successful SDK call must precede any remote deletion."""
        self.name, self.steps = row["provider"], steps
        self.count = len(steps)
        self.key = "bw-" + uuid4().hex
        savers = {
            "oya": self._oya,
            "browser-use": self._workflow,
            "browserbase": self._stagehand,
            "kernel": self._script,
            "steel": self._script,
            "anchor": self._script,
        }
        if self.name not in savers:
            raise AbortStudy("unsupported")
        await savers[self.name](steps, row, env, prompt)

    async def _script(self, steps, row, env, prompt):
        # Materialize only the fields required by the fixed script.
        self.steps = [{k: step[k] for k in ("action", "xpath", "value")} for step in steps]

    async def _oya(self, steps, row, env, prompt):
        for i, step in enumerate(steps):
            if step["action"] == "enter" and (
                not i or steps[i - 1]["action"] != "fill" or steps[i - 1]["xpath"] != step["xpath"]
            ):
                raise AbortStudy("unsupported_focus")
        client = await self.enter_async_context(
            oya_browser.AsyncOya(api_key=env["OYA_API_KEY"], base_url=oya_origin(env))
        )
        pb = dict(name=self.key, prompt=prompt, steps=list(map(_classic, steps)))
        doc = dict(format="oya-playbook", version=1, playbook=pb)
        row["import_requested"] = True
        try:
            result = await client.playbooks.import_(doc, name=self.key, overwrite=False)
        except BaseException as exc:
            # A timed-out create may have succeeded. Only delete after proving ownership.
            if getattr(exc, "status", None) != HTTPStatus.CONFLICT:
                self.push_async_callback(self._reconcile, client.playbooks, doc, row)
            raise
        self.push_async_callback(client.playbooks.remove, self.key)
        if result.get("name") != self.key or result.get("steps") != self.count:
            raise AbortStudy("unconfirmed_import")

    async def _workflow(self, steps, row, env, prompt):
        schema = dict(
            name="Retrieval",
            description="BrowserWars",
            version="1",
            input_schema=[],
            steps=[*map(_workflow, steps), dict(type="extract", extractionGoal=prompt)],
        )
        self.data = dict(artifact=schema, delay=SETTLE_SECONDS)
        await _bridge(self.name, self.data)

    async def _stagehand(self, steps, row, env, prompt):
        folder = self.enter_context(tempfile.TemporaryDirectory())
        self.data = dict(
            dir=folder,
            instruction=prompt,
            start=env.get("WEBARENA_URL", ARENA_ORIGIN) + "/admin",
            count=self.count,
            timeout=TIMEOUT * MS,
        )
        await _bridge(self.name, dict(self.data, artifact=list(map(_stagehand, steps))))

    async def _reconcile(self, books, doc, row):
        try:
            remote = await books.export(self.key)
        except Exception as exc:
            if getattr(exc, "status", None) != HTTPStatus.NOT_FOUND:
                row["cleanup_failed"] = True
            return
        if not isinstance(remote, dict):
            row["cleanup_failed"] = True
            return
        actual = remote.get("playbook", {})
        if all(actual.get(k) == v for k, v in doc["playbook"].items()):
            await books.remove(self.key)
        else:
            row["cleanup_failed"] = True

    async def replay(self, page, endpoint, row):
        """Confirm execution of every saved action before extracting a fresh answer."""
        row.update(replay="attempted", action_count=self.count)
        executors = {
            "oya": self._playbook,
            "browserbase": self._external,
            "browser-use": self._external,
            "kernel": self._kernel,
            "steel": self._steel,
            "anchor": self._steel,
        }
        if self.name not in executors:
            raise AbortStudy("unsupported")
        await executors[self.name](page, endpoint, row)
        row.update(replay="hit" if self.name == "browserbase" else "completed", fallback=False)

    async def _playbook(self, page, endpoint, row):
        await _play(endpoint.oya_session, page, self.key, self.count, row)

    async def _external(self, page, endpoint, row):
        if self.name == "browser-use":
            endpoint = await endpoint.reconnect()
        await _bridge(self.name, dict(self.data, cdp=endpoint.url, headers=endpoint.headers, url=page.url))

    async def _kernel(self, page, endpoint, row):
        await page.evaluate("mark => { window.name = mark }", self.key)
        data = dict(steps=self.steps, marker=self.key, delay=SETTLE_SECONDS * MS, actionTimeout=ACTION_MS)
        code = (
            "const {steps,marker,delay,actionTimeout}="
            + json.dumps(data)
            + ";\n"
            + (ROOT / "kernel.js").read_text()
        )
        result = await endpoint.execute(code)
        if not result.success or result.result != self.count:
            raise AbortStudy("kernel_script_failed")

    async def _steel(self, page, endpoint, row):
        for step in self.steps:
            el = page.locator("xpath=" + step["xpath"])
            value = step["value"]
            actions = dict(
                click=el.click,
                fill=lambda: el.fill(value),
                enter=lambda: el.press("Enter"),
                select=lambda: el.select_option(label=value),
            )
            await actions[step["action"]]()
            await asyncio.sleep(SETTLE_SECONDS)
