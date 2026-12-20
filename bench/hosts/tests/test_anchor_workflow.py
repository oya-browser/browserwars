"""Exercise the pinned Anchor SDK and its response envelopes on a synthetic in-memory transport."""

import json
import unittest
from base64 import b64encode
from uuid import uuid4

import anchorbrowser
import httpx

from agent import AbortStudy
from anchor_workflow import AnchorWorkflow, planned_agents


def graph(*parts):
    """Fixture code is inert JSON. No generated script is ever executed in this process."""
    return b64encode(json.dumps({"segments": parts}).encode()).decode()


class WorkflowTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.requests = []
        self.id, self.version, self.run_id = (str(uuid4()) for _ in range(3))
        self.first, self.second = str(uuid4()), str(uuid4())
        http = await self.enterAsyncContext(httpx.AsyncClient(transport=httpx.MockTransport(self.respond)))
        client = anchorbrowser.AsyncAnchorbrowser(api_key="synthetic", http_client=http, max_retries=0)
        self.workflow = AnchorWorkflow(await self.enterAsyncContext(client))
        self.workflow.first_session = self.first
        self.owner = self.workflow.name
        self.fallback = False
        self.session = dict(session_id=self.second, steps=0)
        self.result = dict(run_id=self.run_id, status="success", session_id=self.second, result={"model_calls": 0})

    async def respond(self, request):
        """Never use real account state, network or browser sessions in this replay contract."""
        self.requests.append((request.method, request.url.path, json.loads(request.content or b"{}")))
        version = dict(id=self.version, taskId=self.id, code=graph({"type": "ui", "deterministic": "action"}))
        task = dict(id=self.id, name=self.owner, aiFallbackEnabled=self.fallback)
        routes = {
            ("POST", "/v2/tasks/generate"): dict(id=self.id, status="generating"),
            ("GET", f"/v2/tasks/{self.id}/generation-status"): dict(id=self.id, status="ready"),
            ("GET", f"/v1/task/{self.id}"): dict(data=task),
            ("PUT", f"/v1/task/{self.id}"): dict(data=task),
            ("GET", f"/v1/task/{self.id}/latest"): dict(data=version),
            ("POST", f"/v2/tasks/{self.id}/run"): dict(run_id=self.run_id, status="queued"),
            ("GET", f"/v2/tasks/runs/{self.run_id}/status"): self.result,
            ("GET", f"/v1/sessions/{self.second}"): dict(data=self.session),
            ("DELETE", f"/v1/task/{self.id}"): {"data": {"success": True}},
        }
        return httpx.Response(200, json=routes[request.method, request.url.path])

    async def test_demonstration_and_new_session_bound_to_one_owned_task(self):
        await self.workflow.generate("read only")
        self.assertEqual(self.requests[0][2], dict(taskName=self.owner, taskPrompt="read only",
            browser_session_id=self.first, human_intervention=False, ai_fallback_enabled=False, **{"async": True}))
        self.assertEqual(await self.workflow.configure(), 0)
        row = {}
        await self.workflow.replay(self.second, row)
        self.assertEqual(self.requests[-2][2], dict(session_id=self.second, input_params={},
                                                  cleanup_sessions=False, version_id=self.version))
        self.assertTrue(row["session_verified"])
        self.assertIsNone(row["replay_model_calls"])
        await self.workflow.remove()
        self.assertEqual(self.requests[-1][0], "DELETE")

    async def test_unverified_fallback_never_runs(self):
        self.fallback = True
        await self.workflow.generate("read")
        with self.assertRaisesRegex(AbortStudy, "fallback_unconfirmed"):
            await self.workflow.configure()
        with self.assertRaisesRegex(AbortStudy, "unavailable_workflow"):
            await self.workflow.replay(self.second, {})
        self.assertFalse(any(path.endswith("/run") for _, path, _ in self.requests))

    async def test_steps_belong_to_the_replay_session_and_cannot_repair_missing_call_counts(self):
        await self.workflow.generate("read")
        await self.workflow.configure()
        row = {}
        await self.workflow.replay(self.second, row)
        self.assertEqual(await self.workflow.agent_steps(), 0)
        self.assertIsNone(row["replay_model_calls"])
        self.session["session_id"] = self.first
        self.assertIsNone(await self.workflow.agent_steps())
        with self.assertRaisesRegex(AbortStudy, "unavailable_workflow"):
            await self.workflow.replay(self.second, {})

    async def test_another_task_is_never_updated_or_deleted(self):
        self.owner = "other"
        await self.workflow.generate("read")
        for operation in (self.workflow.configure, self.workflow.remove):
            with self.assertRaisesRegex(AbortStudy, "unconfirmed_owner"):
                await operation()
        self.assertFalse(any(method in {"DELETE", "PUT"} for method, _, _ in self.requests))

    async def test_reuse_or_substitution_of_the_first_session_is_rejected(self):
        await self.workflow.generate("read")
        await self.workflow.configure()
        self.result["session_id"] = self.first
        for session in (self.first, self.second):
            with self.assertRaisesRegex(AbortStudy, "anchor_session"):
                await self.workflow.replay(session, {})
        self.assertEqual(sum(path.endswith("/run") for _, path, _ in self.requests), 1)

    def test_planned_agents_are_distinct_from_fallback_and_missing_data(self):
        self.assertIsNone(planned_agents("unrecognized"))
        self.assertIsNone(planned_agents(graph({"type": "unknown"})))
        self.assertEqual(planned_agents(graph({"type": "agent"}, {"type": "network", "deterministic": None},
                                             {"type": "ui", "deterministic": "click"})), 2)
