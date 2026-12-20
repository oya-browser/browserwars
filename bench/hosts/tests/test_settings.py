"""Check dotenv, reset boundaries and report integrity with synthetic inputs and no CLI execution."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from constants import KEYS
from evidence import verify
from fixture import restore
from settings import read_settings
from study import manifest, missing, summarize, validate_live
from workload import digest, tasks


class SettingsTest(unittest.TestCase):
    """The private file must be sufficient and never copied into public evidence."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        path = self.root / ".env"
        self.providers = list(KEYS)
        self.marker = "private-${VALUE}"
        entries = dict.fromkeys(missing({}, self.providers), self.marker)
        entries.update(
            WEBARENA_URL="https://arena.example.org",
            WEBARENA_ADMIN_LOGIN="fixture:password",
            BENCH_REGION="us-east",
            WEBARENA_IMAGE="sha256:" + "0" * 64,
        )
        path.write_text("".join(f"{key}={value}\n" for key, value in entries.items()))
        self.env = read_settings(path)

    def test_values_are_literal(self):
        self.assertEqual(self.env["GEMINI_API_KEY"], self.marker)
        validate_live(self.env, self.providers)
        self.env.pop("STEEL_API_KEY")
        self.assertEqual(missing(self.env, self.providers), ["STEEL_API_KEY"])
        validate_live(self.env, ["kernel", "oya"])
        with self.assertRaises(ValueError):
            validate_live(self.env, self.providers)

    def test_reject_oversized_plan_before_scheduling(self):
        cases, dataset = tasks()
        args = SimpleNamespace(providers=self.providers, rounds=1, seed=7, tasks=[41])
        plan = manifest(args, self.env, cases, dataset)
        for change in ({"rounds": 10**12}, {"providers": ["oya", "oya"]}, {"schedule": []}):
            edited = {**plan, **change}
            edited.pop("plan_hash")
            edited["plan_hash"] = digest(edited)
            (self.root / "plan.json").write_text(json.dumps(edited))
            with patch("evidence.schedule") as allocate, self.assertRaises(ValueError):
                verify(self.root)
            allocate.assert_not_called()

    def test_report_replay_and_tampering(self):
        cases, dataset = tasks()
        args = SimpleNamespace(providers=self.providers, rounds=1, seed=7, tasks=[41])
        plan = manifest(args, self.env, cases, dataset)
        self.assertNotIn(self.marker, json.dumps(plan))
        self.assertNotIn("fixture:password", json.dumps(plan))
        rows = [
            dict(
                job,
                outcome="pass",
                input=2,
                output=3,
                usage_complete=True,
                cleanup_failed=False,
                startup_ms=100,
                completion_ms=5,
                browser_build="123",
                model_version="gemini-test",
                start_hash="same",
                plan_hash=plan["plan_hash"],
                prompt_hash=plan["prompts"]["41"],
            )
            for job in plan["schedule"]
        ]
        from costs import charge

        for row in rows:
            row["usd"] = charge(row, plan["day"])
        report = summarize(plan, rows)
        (self.root / "plan.json").write_text(json.dumps(plan))
        (self.root / "summary.json").write_text(json.dumps(report))
        path = self.root / "attempts.jsonl"
        path.write_text("".join(json.dumps(dict(row, trace_hash=digest(row))) + "\n" for row in rows))
        self.assertEqual(verify(self.root), report)
        path.write_text(path.read_text().replace('"input": 2', '"input": 1'))
        with self.assertRaises(ValueError):
            verify(self.root)


class RestoreTest(unittest.IsolatedAsyncioTestCase):
    """Only confirmed snapshot restores can proceed to session provisioning."""

    async def test_wrong_image(self):
        http = MagicMock()
        http.post = AsyncMock(return_value=MagicMock())
        http.post.return_value.json.return_value = {"ready": True, "image": "other"}
        env = dict(
            WEBARENA_URL="https://arena.example.org",
            WEBARENA_ADMIN_LOGIN="fixture:synthetic",
            WEBARENA_IMAGE="requested",
            WEBARENA_RESET_URL="https://restore.example.org/reset",
            WEBARENA_RESET_TOKEN="synthetic",
        )
        with self.assertRaises(ValueError):
            await restore(http, env)
        http.post.assert_awaited_once()
        http.post.return_value.json.return_value["image"] = "requested"
        await restore(http, env)
