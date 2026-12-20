"""Exercise public study generation, fake attempts, cost export and offline verification as one flow."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from evidence import verify
from runner import run
from study import manifest
from workload import digest, tasks


async def successful_block(jobs, *args, checkpoint=None):
    """Represent three matched sessions without starting a browser or an evaluator."""
    return [
        dict(
            job,
            outcome="pass",
            phase="grade",
            prompt_hash=args[-3]["prompts"]["344"],
            artifact="saved" if job["arm"] == "first" else None,
            conversion_ms=30,
            replay="completed" if job["arm"] == "optimized" else None,
            fallback=False,
            start_hash="dashboard",
            usage_complete=True,
            browser_build="123",
            cleanup_failed=False,
            cloud_ms=5000,
            completion_ms=200 if job["arm"] == "optimized" else 400,
            model_version="gemini-3.6-flash",
            input=250,
            output=20,
        )
        for job in jobs
    ], False


class EvidenceTest(unittest.IsolatedAsyncioTestCase):
    """A self-consistent trace digest alone cannot authorize fabricated arithmetic."""

    async def test_recompute_paid_arithmetic(self):
        cases, dataset = tasks()
        plan = manifest(
            SimpleNamespace(providers=["steel"], tasks=[344], rounds=1, study="reuse", seed=1),
            {},
            cases,
            dataset,
        )
        with (
            tempfile.TemporaryDirectory() as scratch,
            patch("runner.ROOT", Path(scratch)),
            patch("runner.block", successful_block),
            patch("runner.async_playwright"),
            patch("runner.evaluator"),
            patch("runner.httpx.AsyncClient"),
        ):
            directory, rows, report = await run(plan, {}, cases)
            self.assertEqual(verify(directory), report)
            self.assertEqual(report["providers"]["steel"]["speedup"], 2)
            row = rows[-1]
            row.pop("trace_hash")
            row["usd"]["hosting"] = 999
            row["trace_hash"] = digest(row)
            (directory / "attempts.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            with self.assertRaisesRegex(ValueError, "Cost mismatch"):
                verify(directory)
