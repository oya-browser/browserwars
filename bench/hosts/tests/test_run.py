"""Which tasks each selection flag hands to the study."""

import sys
import unittest
from unittest import mock

import run
from workload import tasks


def chosen(*flags):
    with mock.patch.object(sys, "argv", ["run.py", *flags]):
        return run.parse().tasks


class TaskSelectionTest(unittest.TestCase):
    def test_all_selects_every_eligible_task_in_order(self):
        self.assertEqual(chosen("--all"), sorted(tasks()[0]))

    def test_the_default_stays_one_pilot_task_per_study(self):
        self.assertEqual(chosen(), [41])
        self.assertEqual(chosen("--study", "native", "--providers", "oya"), [344])

    def test_all_cannot_be_combined_with_a_task_list(self):
        with self.assertRaises(SystemExit), mock.patch.object(sys, "stderr"):
            chosen("--all", "--tasks", "41")


class IntegrationTest(unittest.TestCase):
    """The plan line must name what each host's arm runs, for every host in the registry."""

    def test_anchor_native_first_run_is_separate_from_the_shared_script(self):
        self.assertEqual(run._integration("reuse", "anchor")[0], "Shared Playwright CDP script (native cache unverified)")
        self.assertEqual(run._integration("native", "anchor"), ["Perform Web Task", "first run only", "Ready"])
        self.assertEqual(run._integration("native", "steel"), ["no native replay feature"])

    def test_only_sessions_that_the_runner_can_open_count_toward_the_limit(self):
        jobs = [dict(provider=name, arm=arm) for name in ("anchor", "oya", "steel") for arm in ("generate", "replay")]
        self.assertEqual(run._billable(dict(study="native", schedule=jobs)), 3)
        self.assertEqual(run._billable(dict(study="reuse", schedule=jobs)), len(jobs))


if __name__ == "__main__":
    unittest.main()
