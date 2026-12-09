"""Scripted pilot run (plan D5 / V1).

Executes S0-S7 with deterministic, scripted role functions through the real
Workflow APIs. This demonstrates the mechanics (gates, handoffs, checkpoints,
validators) with measured counts recorded in the delivery note. It does not
demonstrate autonomous-agent quality; no such claim is made.
"""

from __future__ import annotations

import csv
import io
import os
import subprocess
import sys
import uuid
from pathlib import Path

from .orchestrator import Workflow
from .validator import (
    check_intake_complete,
    check_join_barrier,
    check_synthesis_traceability,
    validate_evidence_matrix,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = REPO_ROOT / "workflow" / "templates"

EVIDENCE_ROWS = [
    # claim_id, claim, rq, source_title, url, locator, type, stance, status, notes
    ("C1", "Handoffs transfer control to a specialist agent; manager-as-tool keeps the manager accountable for the final answer.",
     "RQ1", "OpenAI Agents SDK - Orchestration and handoffs",
     "https://developers.openai.com/api/docs/guides/agents/orchestration",
     "Choose the orchestration pattern table; triage_agent handoffs example",
     "official-docs", "supports", "VERIFIED", "Pattern E1"),
    ("C2", "Execution can pause for approval input, persist state via a checkpointer keyed by thread ID, and resume with Command(resume=...).",
     "RQ2", "LangGraph - Interrupts",
     "https://docs.langchain.com/oss/python/langgraph/interrupts",
     "approval_node interrupt() example; Resuming interrupts",
     "official-docs", "supports", "VERIFIED", "Pattern E2"),
    ("C3", "Durable execution resumes from the last recorded state without reprocessing completed steps.",
     "RQ2", "LangGraph - Durable execution",
     "https://docs.langchain.com/oss/python/langgraph/durable-execution",
     "definition paragraph",
     "official-docs", "supports", "VERIFIED", "Pattern E3"),
    ("C4", "An agent may hand off to the user as an explicit target when it cannot proceed.",
     "RQ3", "AutoGen - Swarm",
     "https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/swarm.html",
     "Customer Support Example (Travel Agent / Flights Refunder / user)",
     "official-docs", "supports", "VERIFIED", "Pattern E4"),
    ("C5", "Built-in termination conditions include max-message, token-usage, timeout, handoff, and external termination.",
     "RQ3", "AutoGen - Termination",
     "https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/termination.html",
     "Built-In Termination Conditions list",
     "official-docs", "supports", "VERIFIED", "Pattern E5"),
]


def _template(name: str) -> str:
    return (TEMPLATES / name).read_text(encoding="utf-8")


def _csv(rows) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["claim_id", "claim", "research_question_id", "source_title",
                     "source_url_or_path", "locator", "source_type",
                     "supports_or_refutes", "verifier_status", "notes"])
    writer.writerows(rows)
    return buf.getvalue()


def _packet(wf: Workflow, from_role: str, to_role: str, s_from: str, s_to: str,
            inputs: list[str], expected: str, nxt: str, gate=None, attempt=1, max_attempts=3):
    pkt = {
        "handoff_id": str(uuid.uuid4()),
        "task_id": wf.manifest["task_id"],
        "run_id": wf.manifest["run_id"],
        "from_role": from_role, "to_role": to_role,
        "stage_from": s_from, "stage_to": s_to,
        "attempt": attempt, "max_attempts": max_attempts,
        "inputs": [{"path": p, "sha256": _sha(wf, p)} for p in inputs],
        "acceptance_criteria_ref": "00-intake/acceptance-criteria.yaml",
        "decisions": [], "open_questions": [], "risks": [],
        "constraints": {"allowed_tools": [], "denied_tools": [],
                        "external_writes_require_gate": True},
        "expected_output": expected, "next_action": nxt,
        "gate_required": gate, "status": "PROPOSED",
    }
    rec = wf.issue_handoff(pkt)
    if rec.get("status") == "REJECTED":
        raise RuntimeError(f"pilot handoff rejected: {rec.get('validation_errors')}")
    wf.ack_handoff(pkt["handoff_id"], "ACCEPTED", to_role)
    return pkt["handoff_id"]


def _sha(wf: Workflow, rel: str) -> str:
    from .validator import sha256_of

    return sha256_of(wf.run_dir / rel)


def run_pilot(base_dir: Path | None = None) -> Path:
    base = Path(base_dir) if base_dir else REPO_ROOT / "runs"
    wf = Workflow.create(base, "pilot-multi-agent-workflow", "run-001")

    # S0 Intake (INTAKE)
    wf.transition("INTAKE_REVIEW")
    brief = _template("task-brief.md").replace(
        "- Task ID:", "- Task ID: pilot-multi-agent-workflow").replace(
        "- Run ID:", "- Run ID: run-001").replace(
        "- Requester:", "- Requester: pilot requester")
    brief = brief.replace("## Objective\n", "## Objective\nDemonstrate the S0-S7 workflow mechanics end-to-end.\n")
    brief = brief.replace("## Constraints\n", "## Constraints\nStdlib-only Python; no external writes.\n")
    brief = brief.replace("## Definition of done\n", "## Definition of done\nAll gates G0-G6 recorded; validator passes; tests pass.\n")
    brief = brief.replace("## Inputs available (paths/URLs)\n", "## Inputs available (paths/URLs)\nworkflow/templates/, .kilo/agent/ role cards, public docs E1-E5 in plan section 1.\n")
    criteria = _template("acceptance-criteria.yaml").replace(
        'statement: ""',
        'statement: "S0-S7 artifacts exist, gates G0-G6 recorded, run validates, tests pass."')
    wf.write_artifact("00-intake/task-brief.md", brief, "S0", "INTAKE")
    wf.write_artifact("00-intake/acceptance-criteria.yaml", criteria, "S0", "INTAKE")
    wf.write_artifact("00-intake/unknowns.md", _template("unknowns.md"), "S0", "INTAKE")
    intake_errors = check_intake_complete(wf.run_dir)
    if intake_errors:
        wf.escalate_to_user("intake incomplete", intake_errors)
        raise RuntimeError(f"pilot intake failed: {intake_errors}")
    wf.record_gate("G0", True, "pilot-requester", "intake complete")

    # S1 Research plan (RESEARCH) + G1
    wf.transition("READY_FOR_RESEARCH")
    plan = _template("research-plan.md").replace(
        "|---|---|---|---|",
        "|---|---|---|---||\n| RQ1 | Who owns the final answer vs stage work? | OpenAI docs (E1) | Example located |\n"
        "| RQ2 | How do runs pause/resume safely? | LangGraph docs (E2,E3) | Example located |\n"
        "| RQ3 | How are humans and loop bounds represented? | AutoGen docs (E4,E5) | Example located |")
    wf.write_artifact("01-research-plan/research-plan.md", plan, "S1", "RESEARCH")
    wf.write_artifact("01-research-plan/evidence-matrix.csv", _template("evidence-matrix.csv"), "S1", "RESEARCH")
    wf.record_gate("G1", True, "pilot-requester", "research plan approved")
    _packet(wf, "INTAKE", "RESEARCH", "S0", "S1",
            ["00-intake/task-brief.md", "00-intake/acceptance-criteria.yaml"],
            "research plan + evidence skeleton", "execute S2 shards", gate="G1")

    # S2 Research shards (RESEARCH x3, disjoint files) + join barrier
    wf.transition("RESEARCHING")
    shard_rqs = {"shard-rq1": ["RQ1"], "shard-rq2": ["RQ2"], "shard-rq3": ["RQ3"]}
    for shard, rqs in shard_rqs.items():
        rows = [r for r in EVIDENCE_ROWS if r[2] in rqs]
        note = f"# Source notes ({shard})\n\n" + "\n".join(
            f"- [{r[0]}] {r[1]} ({r[4]}, locator: {r[5]})" for r in rows) + "\n"
        wf.write_artifact(f"02-research/source-notes/{shard}.md", note, "S2", "RESEARCH")
    wf.write_artifact("03-verification/evidence-matrix.csv", _csv(EVIDENCE_ROWS), "S3", "VERIFY")

    # S3 Verification & synthesis (VERIFY) + G3
    wf.transition("VERIFYING")
    matrix_rel = "03-verification/evidence-matrix.csv"
    errors = validate_evidence_matrix(wf.run_dir / matrix_rel)
    errors += check_join_barrier(["RQ1", "RQ2", "RQ3"], wf.run_dir / matrix_rel)
    if errors:
        raise RuntimeError(f"pilot verification failed: {errors}")
    synthesis = (
        "# Synthesis\n\n"
        "- Stage ownership transfers by handoff while the Orchestrator keeps final-answer ownership [C1].\n"
        "- Gates pause with persisted state and resume by ID [C2][C3].\n"
        "- USER is an explicit routing target and loops are bounded [C4][C5].\n"
    )
    wf.write_artifact("03-verification/synthesis.md", synthesis, "S3", "VERIFY")
    trace_errors = check_synthesis_traceability(
        wf.run_dir / "03-verification/synthesis.md", wf.run_dir / matrix_rel)
    if trace_errors:
        raise RuntimeError(f"pilot synthesis audit failed: {trace_errors}")
    wf.record_gate("G3", True, "VERIFY", "all cited claims VERIFIED with locators")
    wf.transition("SYNTHESIZED")

    # S4 Development plan (ARCH) + G4
    wf.transition("DEV_PLANNING")
    devplan = _template("dev-plan.md").replace(
        "|---|---|---|---|",
        "|---|---|---|---||\n| T1 | DEV | workflow/orchestrator.py, workflow/validator.py | AC1 |\n"
        "| T2 | DEV | workflow/templates/, workflow/schemas/ | AC1 |\n"
        "| T3 | QA | tests/test_workflow.py | AC1 |")
    wf.write_artifact("04-development-plan/dev-plan.md", devplan, "S4", "ARCH")
    wf.record_gate("G4", True, "pilot-requester", "dev plan approved; external writes still gated")
    _packet(wf, "VERIFY", "ARCH", "S3", "S4",
            ["03-verification/synthesis.md", "03-verification/evidence-matrix.csv"],
            "dev plan", "approve at G4 then implement", gate="G4")

    # S5 Development (DEV) - gated external-action check exercised, then notes
    wf.transition("DEVELOPING")
    wf.require_gate("G4")
    _packet(wf, "ARCH", "DEV", "S4", "S5",
            ["04-development-plan/dev-plan.md"], "implementation", "implement T1-T3", gate="G4")
    notes = _template("implementation-notes.md").replace(
        "## Changes made (per dev task)",
        "## Changes made (per dev task)\nT1-T3 implemented in workflow/ package and tests/ (see repository tree).")
    wf.write_artifact("05-development/implementation-notes.md", notes, "S5", "DEV")

    # S6 QA (QA): run the real test suite as the acceptance check + G5
    wf.transition("QA")
    env = dict(os.environ, WORKFLOW_IN_PILOT="1")
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        cwd=REPO_ROOT, capture_output=True, text=True, env=env, timeout=300,
    )
    tail = "\n".join((proc.stderr or proc.stdout).strip().splitlines()[-5:])
    if proc.returncode != 0:
        wf.write_artifact("06-qa/qa-report.md",
                          f"# QA report\n\nResult: FAIL\n\n```\n{tail}\n```\n", "S6", "QA")
        wf.record_gate("G5", False, "QA", "test suite failed (see qa-report.md)")
        raise RuntimeError(f"pilot QA failed:\n{tail}")
    qa = _template("qa-report.md").replace(
        "Result: PASS | FAIL",
        "Result: PASS\n\nTest suite output (tail):\n\n```\n" + tail + "\n```")
    wf.write_artifact("06-qa/qa-report.md", qa, "S6", "QA")
    wf.record_gate("G5", True, "QA", "test suite passed")

    # S7 Delivery (ORCH) + G6
    wf.transition("DELIVERY")
    accepted = sum(1 for h in wf.manifest["handoffs"].values() if h.get("status") == "ACCEPTED")
    delivery = _template("delivery-note.md").replace(
        "## What was delivered",
        "## What was delivered\nScripted pilot of the S0-S7 workflow (mechanics demonstration).\n")
    delivery = delivery.replace(
        "## Evidence basis (claim IDs → evidence-matrix rows)",
        "## Evidence basis (claim IDs → evidence-matrix rows)\nC1-C5 in 03-verification/evidence-matrix.csv; synthesis in 03-verification/synthesis.md.\n")
    delivery = delivery.replace(
        "## Verification performed (gates + test results)",
        "## Verification performed (gates + test results)\n"
        f"Gates passed: {[g['gate_id'] for g in wf.manifest['gates'] if g['passed']]}. "
        f"Accepted handoffs: {accepted}. Test suite tail:\n\n```\n{tail}\n```\n")
    delivery = delivery.replace(
        "## Residual risks and gaps (incl. UNVERIFIED items, if any)",
        "## Residual risks and gaps (incl. UNVERIFIED items, if any)\n"
        "Pilot role functions are scripted, not autonomous agents. No UNVERIFIED claims carried forward.\n")
    wf.write_artifact("07-delivery/delivery-note.md", delivery, "S7", "ORCH")
    wf.record_gate("G6", True, "pilot-requester", "pilot accepted")
    wf.transition("DONE")

    validation_errors = wf.validate()
    if validation_errors:
        raise RuntimeError(f"pilot run validation failed: {validation_errors}")
    return wf.run_dir


if __name__ == "__main__":
    print(run_pilot())
