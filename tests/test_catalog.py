"""Tests for workflow/catalog.py SQLite persistence."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from workflow.catalog import Catalog  # noqa: E402


class CatalogTests(unittest.TestCase):
    def test_run_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            catalog = Catalog(Path(tmp) / "catalog.db")
            try:
                run_id = catalog.start_run("demo-task")
                self.assertGreaterEqual(run_id, 1)
                catalog.set_stage(run_id, "research", "complete")
                catalog.add_artifact(run_id, "approach", "research/demo/approach.md")
                catalog.add_evidence(
                    run_id, "Claim A", "source.py", "line 1", "verified"
                )
                catalog.finish_run(run_id, "complete")

                run = catalog.get_run(run_id)
                self.assertEqual(run["task"], "demo-task")
                self.assertEqual(run["status"], "complete")
                self.assertEqual(run["current_stage"], "research")
                self.assertEqual(len(run["artifacts"]), 1)
                self.assertEqual(run["artifacts"][0]["kind"], "approach")
                self.assertEqual(len(run["evidence"]), 1)
                self.assertEqual(run["evidence"][0]["status"], "verified")
                self.assertIsNone(catalog.get_run(999999))
            finally:
                catalog.close()


if __name__ == "__main__":
    unittest.main()
