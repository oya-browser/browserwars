"""Check the published grader's data types in memory with synthetic test inputs."""

import json
import unittest
from importlib.resources import files

from workload import evaluator, grade


class GraderTest(unittest.TestCase):
    """Known answer and negative control exercise the actual scorer without a browser."""

    def test_retrieval(self):
        origin = "https://arena.example.org"
        asset = files("webarena_verified").joinpath("assets", "dataset", "webarena-verified.json")
        row = next(t for t in json.loads(asset.read_bytes()) if t["task_id"] == 41)
        judge = evaluator(origin)
        events = [
            {
                "request": {"method": "GET", "url": origin + "/admin", "headers": [], "queryString": []},
                "response": {"status": 200, "headers": [], "content": {"size": 0}},
            }
        ]
        answer = row["eval"][0]["expected"]
        self.assertEqual(grade(judge, 41, answer, events), "pass")
        self.assertEqual(grade(judge, 41, dict(answer, retrieved_data=["wrong"]), events), "fail")
