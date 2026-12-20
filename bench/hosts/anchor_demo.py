"""Use Anchor's explicit action capture route, with the benchmark agent supplying every browser action."""

import asyncio
from contextlib import asynccontextmanager
from time import monotonic
from urllib.parse import quote, urlencode

import anchorbrowser

from agent import AbortStudy
from anchor_native import bind_task
from anchor_workflow import AnchorWorkflow
from constants import ANCHOR_CONNECTION, MS, POLL_INTERVAL, RELEASE_TIMEOUT
from providers import Endpoint, anchor_options
from workload import digest


def _data(response):
    if not isinstance(response, dict):
        raise AbortStudy("demo_response")
    return response["data"] if isinstance(response.get("data"), dict) else response


class Demonstration(AnchorWorkflow):
    """Own the recording and the generated task from creation until explicit, bounded cleanup."""

    submitted = False
    ended = False

    def __init__(self, client, description, checkpoint):
        super().__init__(client)
        self.description = description
        self.checkpoint = checkpoint

    async def _create(self, row):
        row.update(name_hash=digest(self.name), cleanup_task="unknown", demonstration="requested")
        self.checkpoint([row])
        body = dict(task_name=self.name, task_description=self.description, session_config=anchor_options())
        response = _data(await self.client.post("/v1/demonstrations/", body=body, cast_to=object))
        self.first_session, self.task_id = response.get("session_id"), response.get("task_id")
        if not self.first_session or not self.task_id:
            raise AbortStudy("demo_receipt")
        self.path = "/v1/demonstrations/" + quote(self.first_session, safe="")
        row["demonstration"] = "recording"
        self.checkpoint([row])

    @asynccontextmanager
    async def session(self, provider, env, row):
        """Ignore share links. Connect only to the returned owned session at Anchor's fixed CDP origin."""
        if provider != "anchor" or row["arm"] != "generate":
            raise AbortStudy("demo_scope")
        try:
            await self._create(row)
            query = urlencode(dict(sessionId=self.first_session, apiKey=env["ANCHORBROWSER_API_KEY"]))
            yield Endpoint(f"{ANCHOR_CONNECTION}?{query}", anchor_session_id=self.first_session,
                           anchor_task=bind_task(self.client, self.first_session))
            if row.get("outcome") == "pass" and not row["cleanup_failed"]:
                await self._complete(row)
        except anchorbrowser.APIStatusError as exc:
            raise AbortStudy(f"demo_http_{exc.status_code}") from None
        finally:
            if not self.first_session:
                # Deleting the task does not confirm release of a browser without a session receipt.
                row["cleanup_failed"] = True
            elif not self.ended:
                await self._stop(row)

    def _same(self, data):
        if data.get("session_id") != self.first_session or data.get("task_id") != self.task_id:
            raise AbortStudy("demo_identity")

    async def _complete(self, row):
        """Complete at most once after a passing grade, while the hosted lease still exists."""
        started = monotonic()
        row["demonstration"] = "submitting"
        self.checkpoint([row])
        try:
            data = _data(await self.client.post(self.path + "/recording/complete", cast_to=object))
            self._same(data)
            if data.get("status") not in ("processing", "completed"):
                raise AbortStudy("demo_incomplete")
            self.submitted = self.ended = True
            row["demonstration"] = "submitted"
        except Exception:
            # Preserve the grade if submission fails. No second generation request is allowed.
            row["demonstration"] = "unconfirmed"
        finally:
            row["submission_ms"] = round((monotonic() - started) * MS)

    async def _stop(self, row):
        """Never submit a failed demonstration or let a stop failure mask caller cancellation."""
        row["cleanup_failed"], prior = True, row["cleanup_failed"]
        path = "/v1/demonstrations/" + quote(self.first_session, safe="") + "/stop"
        try:
            async with asyncio.timeout(RELEASE_TIMEOUT):
                result = _data(await self.client.post(path, cast_to=object))
                if result.get("success") is True:
                    self.ended = True
                    row["cleanup_failed"] = prior
        except Exception:
            pass

    async def generate(self, instruction):
        """Completion already started generation. Only poll outside the fixture lease."""
        if not self.submitted:
            raise AbortStudy("demo_incomplete")
        while True:
            data = _data(await self.client.get(self.path, cast_to=object))
            if data.get("status") == "completed":
                self._same(data)
                return
            if data.get("status") != "processing":
                raise AbortStudy("generation_failed")
            await asyncio.sleep(POLL_INTERVAL)
