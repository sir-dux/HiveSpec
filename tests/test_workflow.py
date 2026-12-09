"""Validation scenarios V1-V10 from the plan (section 12)."""

import csv
import io
import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path

from workflow import (
    LoopExhausted,
    Workflow,
    check_intake_complete,
    check_join_barrier,
    check_synthesis_traceability,
    find_conflicts,
    validate_evidence_matrix,
    validate_handoff,
)
from workflow.validator import load_manifest, sha256_of

HEADER = ["claim_id", "claim", "research_question_id", "source_title",
          "source_url_or_path", "locator", "source_type",
          "supports_or_refutes", "verifier_status", "notes"]


def matrix_csv(rows) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(HEADER)
    w.writerows(rows)
    return buf.getvalue()


def good_row(cid="C1", status="VERIFIED", stance="supports", claim="Claim text"):
    return [cid, claim, "RQ1", "Source", "https://example.invalid/doc",
            "section 1", "official-docs", stance, status, ""]


def packet_for(wf: Workflow, **over):
    pkt = {
        "handoff_id": str(uuid.uuid4()),
        "task_id": wf.manifest["task_id"],
        "run_id": wf.manifest["run_id"],
        "from_role": "INTAKE", "to_role": "RESEARCH",
        "stage_from": "S0", "stage_to": "S1",
        "attempt": 1, "max_attempts": 3,
        "inputs": [{"path": "00-intake/task-brief.md",
                    "sha256": sha256_of(wf.run_dir / "00-intake/task-brief.md")}],
        "acceptance_criteria_ref": "00-intake/acceptance-criteria.yaml",
        "decisions": [], "open_questions": [], "risks": [],
        "constraints": {"allowed_tools": [], "denied_tools": [],
                        "external_writes_require_gate": True},
        "expected_output": "research plan", "next_action": "plan research",
        "gate_required": "G1", "status": "PROPOSED",
    }
    pkt.update(over)
    return pkt


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wf = Workflow.create(Path(self.tmp.name), "task-1", "run-1")
        self.wf.write_artifact("00-intake/task-brief.md",
                               "# Brief\n\n## Objective\nObj.\n\n## Constraints\nC.\n\n"
                               "## Definition of done\nDone.\n\n## Inputs available (paths/URLs)\nrepo\n",
                               "S0", "INTAKE")
        self.wf.write_artifact("00-intake/acceptance-criteria.yaml",
                               "criteria:\n  - id: AC1\n    statement: works\n", "S0", "INTAKE")


class TestScenarios(Base):
    def test_v1_happy_path_and_v10_traceability(self):
        if os.environ.get("WORKFLOW_IN_PILOT"):
            self.skipTest("pilot subprocess guard")
        from workflow.pilot import run_pilot

        run_dir = run_pilot(Path(self.tmp.name) / "runs")
        manifest = load_manifest(run_dir)
        self.assertEqual(manifest["state"], "DONE")
        passed = [g["gate_id"] for g in manifest["gates"] if g["passed"]]
        self.assertEqual(passed, ["G0", "G1", "G3", "G4", "G5", "G6"])
        self.assertEqual(Workflow.resume(run_dir).validate(), [])
        # V10: delivery-note claim IDs all trace to VERIFIED matrix rows
        matrix = run_dir / "03-verification/evidence-matrix.csv"
        self.assertEqual(validate_evidence_matrix(matrix), [])
        delivery = (run_dir / "07-delivery/delivery-note.md").read_text(encoding="utf-8")
        synth = (run_dir / "03-verification/synthesis.md").read_text(encoding="utf-8")
        for cid in ("C1", "C2", "C3", "C4", "C5"):
            self.assertIn(cid, synth)
        self.assertIn("C1-C5", delivery)
        for stage_dir in ("00-intake", "01-research-plan", "02-research/source-notes",
                          "03-verification", "04-development-plan", "05-development",
                          "06-qa", "07-delivery"):
            self.assertTrue(list((run_dir / stage_dir).glob("*")), stage_dir)

    def test_v2_incomplete_intake_needs_input(self):
        self.wf.write_artifact("00-intake/task-brief.md", "# Brief\n\n## Objective\n\n",
                               "S0", "INTAKE")
        errors = check_intake_complete(self.wf.run_dir)
        self.assertTrue(errors)
        self.wf.transition("INTAKE_REVIEW")
        esc = self.wf.escalate_to_user("intake incomplete", errors)
        self.assertEqual(esc["to_role"], "USER")
        self.assertEqual(self.wf.state, "NEEDS_INPUT")

    def test_v3_invalid_handoff_rejected(self):
        bad = packet_for(self.wf, inputs=[{"path": "00-intake/missing.md",
                                            "sha256": "0" * 64}])
        errors = validate_handoff(bad, self.wf.run_dir)
        self.assertTrue(any("E_INPUT_MISSING" in e for e in errors), errors)
        rec = self.wf.issue_handoff(bad)
        self.assertEqual(rec["status"], "REJECTED")
        tampered = packet_for(self.wf)
        tampered["inputs"][0]["sha256"] = "f" * 64
        self.assertTrue(any("E_INPUT_HASH" in e
                            for e in validate_handoff(tampered, self.wf.run_dir)))

    def test_v4_duplicate_handoff_idempotent(self):
        pkt = packet_for(self.wf)
        first = self.wf.issue_handoff(pkt)
        self.wf.ack_handoff(pkt["handoff_id"], "ACCEPTED", "RESEARCH")
        again = self.wf.issue_handoff(pkt)
        self.assertEqual(again["status"], "ACCEPTED")
        self.assertEqual(len(self.wf.manifest["handoffs"]), 1)

    def test_v5_resume_after_checkpoint(self):
        self.wf.transition("INTAKE_REVIEW")
        self.wf.transition("READY_FOR_RESEARCH")
        resumed = Workflow.resume(self.wf.run_dir)
        self.assertEqual(resumed.state, "READY_FOR_RESEARCH")
        paths = {a["path"] for a in resumed.manifest["artifacts"]}
        self.assertIn("00-intake/task-brief.md", paths)
        resumed.transition("RESEARCHING")  # continues without re-running S0

    def test_v6_parallel_merge_conflict(self):
        rows = [good_row("C1", claim="Water boils at 100C"),
                good_row("C2", stance="refutes", claim="Water boils at 100C")]
        p = Path(self.tmp.name) / "m.csv"
        p.write_text(matrix_csv(rows), encoding="utf-8")
        conflicts = find_conflicts(p)
        self.assertEqual(len(conflicts), 1, conflicts)
        # Join barrier: uncovered RQ without sentinel fails; sentinel passes
        self.assertTrue(check_join_barrier(["RQ1", "RQ2"], p))
        sentinel = [good_row("RQ2-NOSOURCE", status="UNVERIFIED")]
        sentinel[0][9] = "NO_SOURCE_FOUND"
        p2 = Path(self.tmp.name) / "m2.csv"
        p2.write_text(matrix_csv(rows + sentinel), encoding="utf-8")
        self.assertEqual(check_join_barrier(["RQ1", "RQ2"], p2), [])

    def test_v7_loop_bound_escalates(self):
        for s in ("INTAKE_REVIEW", "READY_FOR_RESEARCH", "RESEARCHING",
                  "VERIFYING", "SYNTHESIZED", "DEV_PLANNING", "DEVELOPING", "QA"):
            self.wf.transition(s)
        self.wf.transition("DEVELOPING", max_attempts=1)
        self.wf.transition("QA")
        with self.assertRaises(LoopExhausted):
            self.wf.transition("DEVELOPING", max_attempts=1)
        self.assertEqual(self.wf.state, "NEEDS_INPUT")

    def test_v8_unauthorized_external_action_blocked(self):
        with self.assertRaises(PermissionError):
            self.wf.require_gate("G4")
        audit = (self.wf.run_dir / "audit-log.jsonl").read_text(encoding="utf-8")
        self.assertIn("external action denied", audit)
        self.wf.record_gate("G4", True, "requester", "approved")
        self.wf.require_gate("G4")  # now allowed

    def test_v9_unverified_claim_in_synthesis_fails(self):
        rows = [good_row("C1"), good_row("C2", status="UNVERIFIED")]
        p = Path(self.tmp.name) / "m.csv"
        p.write_text(matrix_csv(rows), encoding="utf-8")
        synth = Path(self.tmp.name) / "s.md"
        synth.write_text("Load-bearing claim [C2].\n", encoding="utf-8")
        errors = check_synthesis_traceability(synth, p)
        self.assertTrue(any("C2" in e for e in errors), errors)
        synth.write_text("Load-bearing claim [C1].\n", encoding="utf-8")
        self.assertEqual(check_synthesis_traceability(synth, p), [])

    def test_schemas_are_valid_json_and_templates_exist(self):
        root = Path(__file__).resolve().parent.parent / "workflow"
        for name in ("handoff.schema.json", "run-manifest.schema.json"):
            json.loads((root / "schemas" / name).read_text(encoding="utf-8"))
        for name in ("task-brief.md", "acceptance-criteria.yaml", "unknowns.md",
                     "research-plan.md", "evidence-matrix.csv", "dev-plan.md",
                     "implementation-notes.md", "qa-report.md", "delivery-note.md"):
            self.assertTrue((root / "templates" / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
