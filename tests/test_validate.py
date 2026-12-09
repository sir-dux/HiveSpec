"""Tests for scripts/validate.py structural checks."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from validate import validate_run  # noqa: E402

REQUEST = """# Task Request

## Objective
Do the thing.

## Acceptance criteria
- It works.

## Approval
- Approved by: tester
- Status: approved
"""

QA = """# QA Checklist

- [ ] one
- [ ] two
- [ ] three
- [ ] four
- [ ] five
"""

MATRIX = "claim,source,example,status\nClaim A,source.py,line 1,verified\n"


def build_run_dir(base, matrix=MATRIX, include_approach=True):
    (base / "request.md").write_text(REQUEST, encoding="utf-8")
    if include_approach:
        (base / "approach.md").write_text("# Approach\nChosen.\n", encoding="utf-8")
    (base / "evidence-matrix.csv").write_text(matrix, encoding="utf-8")
    (base / "qa-checklist.md").write_text(QA, encoding="utf-8")


class ValidateRunTests(unittest.TestCase):
    def test_complete_run_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            build_run_dir(base)
            report = validate_run(base)
            self.assertTrue(report["passed"], report)

    def test_missing_artifact_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            build_run_dir(base, include_approach=False)
            report = validate_run(base)
            self.assertFalse(report["passed"])

    def test_row_without_example_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            build_run_dir(
                base,
                matrix="claim,source,example,status\nClaim A,source.py,,verified\n",
            )
            report = validate_run(base)
            self.assertFalse(report["passed"])


if __name__ == "__main__":
    unittest.main()
