"""Tests for scripts/pre_output_audit.py source-grounding checks."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from pre_output_audit import audit_run  # noqa: E402


def write_matrix(base, body):
    (base / "evidence-matrix.csv").write_text(
        "claim,source,example,status\n" + body, encoding="utf-8"
    )


class AuditRunTests(unittest.TestCase):
    def test_all_verified_with_examples_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_matrix(base, "Claim A,source.py,line 1,verified\n")
            report = audit_run(base)
            self.assertTrue(report["passed"], report)
            self.assertEqual(report["rowsChecked"], 1)

    def test_unverified_claim_is_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_matrix(base, "Claim A,source.py,line 1,unverified\n")
            report = audit_run(base)
            self.assertFalse(report["passed"])
            self.assertTrue(any("row 1" in v for v in report["violations"]))

    def test_missing_example_is_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            write_matrix(base, "Claim A,source.py,,verified\n")
            report = audit_run(base)
            self.assertFalse(report["passed"])
            self.assertTrue(any("example" in v for v in report["violations"]))

    def test_missing_matrix_is_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = audit_run(Path(tmp))
            self.assertFalse(report["passed"])
            self.assertEqual(report["rowsChecked"], 0)


if __name__ == "__main__":
    unittest.main()
