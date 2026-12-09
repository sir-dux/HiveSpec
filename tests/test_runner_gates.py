"""Tests for workflow/runner.py stage-gate enforcement."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from workflow.runner import run_workflow  # noqa: E402


def make_base(tmp):
    base = Path(tmp)
    shutil.copytree(ROOT / "templates", base / "templates")
    (base / "dummy.txt").write_text("deliverable\n", encoding="utf-8")
    return base


def make_task(**overrides):
    task = {
        "taskId": "gate-test",
        "objective": "Exercise stage gates",
        "constraints": ["stdlib only"],
        "requiredOutputs": ["delivery.md"],
        "acceptanceCriteria": ["gates enforced"],
        "approver": "tester",
        "approvalBasis": "unit test",
        "sources": ["test fixture"],
        "approaches": ["run stages in a tmp dir"],
        "recommendedApproach": "Run stages in a tmp dir.",
        "findings": [
            {
                "claim": "Fixture row exists",
                "source": "test fixture",
                "example": "row written by run_workflow",
                "status": "verified",
            }
        ],
        "deliverables": ["dummy.txt"],
    }
    task.update(overrides)
    return task


class RunnerGateTests(unittest.TestCase):
    def test_verified_task_completes_with_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = make_base(tmp)
            result = run_workflow(make_task(), base)
            self.assertEqual(result["status"], "complete", result)
            self.assertTrue(
                (base / "reports" / "gate-test" / "delivery.md").is_file()
            )
            self.assertTrue(result["verification"]["structural"])
            self.assertTrue(result["verification"]["audit"])

    def test_unverified_finding_stops_at_research(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = make_base(tmp)
            task = make_task(
                findings=[
                    {
                        "claim": "Ungrounded claim",
                        "source": "nowhere",
                        "example": "something",
                        "status": "unverified",
                    }
                ]
            )
            result = run_workflow(task, base)
            self.assertEqual(result["status"], "stop")
            self.assertEqual(result["stages"]["research"], "blocked")
            self.assertFalse((base / "reports" / "gate-test" / "delivery.md").exists())

    def test_missing_deliverable_stops_at_development(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = make_base(tmp)
            result = run_workflow(make_task(deliverables=["nope.txt"]), base)
            self.assertEqual(result["status"], "stop")
            self.assertEqual(result["stages"]["development"], "blocked")
            self.assertEqual(result["missingDeliverables"], ["nope.txt"])


if __name__ == "__main__":
    unittest.main()
