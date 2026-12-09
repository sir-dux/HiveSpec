"""ORCH state machine: checkpoints, gates, handoff ack, bounded loops.

Implements plan sections 4 (state machine), 6 (handoff rules), 7 (artifact
store/resume), and 9 (failure handling). USER is a first-class routing target
(pattern E4, AutoGen Swarm); back-edges are bounded (pattern E5, AutoGen
termination conditions).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .validator import gate_allows_external, sha256_of, validate_handoff, validate_run_dir

RUN_SUBDIRS = [
    "00-intake", "01-research-plan", "02-research/source-notes",
    "03-verification", "04-development-plan", "05-development",
    "06-qa", "07-delivery",
]

TRANSITIONS: dict[str, set[str]] = {
    "RECEIVED": {"INTAKE_REVIEW", "NEEDS_INPUT", "CANCELLED"},
    "INTAKE_REVIEW": {"READY_FOR_RESEARCH", "NEEDS_INPUT", "BLOCKED", "CANCELLED"},
    "READY_FOR_RESEARCH": {"RESEARCHING", "NEEDS_INPUT", "CANCELLED"},
    "RESEARCHING": {"VERIFYING", "NEEDS_INPUT", "BLOCKED"},
    "VERIFYING": {"SYNTHESIZED", "RESEARCHING", "NEEDS_INPUT", "BLOCKED"},
    "SYNTHESIZED": {"DEV_PLANNING", "NEEDS_INPUT"},
    "DEV_PLANNING": {"DEVELOPING", "NEEDS_INPUT", "BLOCKED"},
    "DEVELOPING": {"DEV_PLANNING", "QA", "NEEDS_INPUT", "BLOCKED"},
    "QA": {"DEVELOPING", "DELIVERY", "NEEDS_INPUT", "BLOCKED"},
    "DELIVERY": {"DONE", "DONE_WITH_GAPS", "NEEDS_INPUT"},
    "NEEDS_INPUT": {
        "INTAKE_REVIEW", "READY_FOR_RESEARCH", "RESEARCHING", "VERIFYING",
        "DEV_PLANNING", "DEVELOPING", "QA", "DELIVERY", "CANCELLED", "BLOCKED",
    },
    "BLOCKED": {"NEEDS_INPUT", "FAILED_RETRYABLE", "FAILED_TERMINAL", "CANCELLED"},
    "FAILED_RETRYABLE": {"NEEDS_INPUT", "FAILED_TERMINAL", "CANCELLED"},
    "FAILED_TERMINAL": set(),
    "CANCELLED": set(),
    "DONE": set(),
    "DONE_WITH_GAPS": set(),
}
BACK_EDGES = {
    ("VERIFYING", "RESEARCHING"),
    ("QA", "DEVELOPING"),
    ("DEVELOPING", "DEV_PLANNING"),
}
HUMAN_GATES = {"G0", "G1", "G4", "G6"}


class WorkflowError(Exception):
    """Raised for invalid transitions/packets."""


class LoopExhausted(WorkflowError):
    """Raised when a bounded back-edge exceeds max_attempts (pattern E5)."""


class Workflow:
    def __init__(self, run_dir: Path, manifest: dict):
        self.run_dir = Path(run_dir)
        self.manifest = manifest

    # -- construction / resume -------------------------------------------------
    @classmethod
    def create(cls, base_dir: Path, task_id: str, run_id: str) -> "Workflow":
        run_dir = Path(base_dir) / task_id / run_id
        if run_dir.exists():
            raise WorkflowError(f"run already exists: {run_dir}")
        for sub in RUN_SUBDIRS:
            (run_dir / sub).mkdir(parents=True, exist_ok=True)
        manifest = {
            "task_id": task_id,
            "run_id": run_id,
            "state": "RECEIVED",
            "artifacts": [],
            "gates": [],
            "handoffs": {},
            "counters": {},
            "created_at": _now(),
        }
        wf = cls(run_dir, manifest)
        wf._audit("CHECKPOINT", "ORCH", [], "run created")
        wf.checkpoint()
        return wf

    @classmethod
    def resume(cls, run_dir: Path) -> "Workflow":
        """Plan section 7 resume: load manifest, verify hashes, continue."""
        errors = validate_run_dir(run_dir)
        if errors:
            raise WorkflowError("cannot resume invalid run: " + "; ".join(errors))
        from .validator import load_manifest

        wf = cls(Path(run_dir), load_manifest(run_dir))
        wf._audit("CHECKPOINT", "ORCH", [], f"resumed from state {wf.state}")
        return wf

    @property
    def state(self) -> str:
        return str(self.manifest["state"])

    # -- persistence ------------------------------------------------------------
    def checkpoint(self) -> None:
        """Persist manifest atomically (patterns E2/E3)."""
        target = self.run_dir / "run-manifest.json"
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(target)

    def _audit(self, event: str, actor: str, refs: list[str], detail: str) -> None:
        record = {
            "ts": _now(), "run_id": self.manifest["run_id"], "event": event,
            "actor_role": actor, "refs": refs, "detail": detail,
        }
        with (self.run_dir / "audit-log.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    # -- artifacts ---------------------------------------------------------------
    def write_artifact(self, rel_path: str, content: str, stage: str, owner_role: str) -> dict:
        target = self.run_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        entry = {"path": rel_path, "sha256": sha256_of(target), "stage": stage, "owner_role": owner_role}
        self.manifest["artifacts"] = [
            a for a in self.manifest["artifacts"] if a["path"] != rel_path
        ] + [entry]
        self.checkpoint()
        return entry

    def validate(self) -> list[str]:
        return validate_run_dir(self.run_dir)

    # -- state machine -------------------------------------------------------------
    def transition(self, to_state: str, max_attempts: int = 3) -> str:
        current = self.state
        if to_state not in TRANSITIONS.get(current, set()):
            raise WorkflowError(f"illegal transition {current} -> {to_state}")
        if (current, to_state) in BACK_EDGES:
            key = f"{current}->{to_state}"
            count = int(self.manifest["counters"].get(key, 0)) + 1
            self.manifest["counters"][key] = count
            if count > max_attempts:
                self.manifest["state"] = "NEEDS_INPUT"
                self._audit("TERMINATE", "ORCH", [key],
                            f"bounded loop exhausted ({count} > {max_attempts}); escalated to USER")
                self.checkpoint()
                raise LoopExhausted(
                    f"back-edge {key} exceeded max_attempts={max_attempts}; run escalated to USER"
                )
        self.manifest["state"] = to_state
        self._audit("CHECKPOINT", "ORCH", [], f"state {current} -> {to_state}")
        self.checkpoint()
        return to_state

    def escalate_to_user(self, reason: str, questions: list[str]) -> dict:
        packet = {
            "handoff_id": str(uuid.uuid4()),
            "task_id": self.manifest["task_id"],
            "run_id": self.manifest["run_id"],
            "from_role": "ORCH",
            "to_role": "USER",
            "stage_from": "S0",
            "stage_to": "S0",
            "attempt": 1,
            "inputs": [],
            "acceptance_criteria_ref": "00-intake/acceptance-criteria.yaml",
            "decisions": [],
            "open_questions": questions,
            "risks": [reason],
            "constraints": {"allowed_tools": [], "denied_tools": [],
                            "external_writes_require_gate": True},
            "expected_output": "user answer recorded as updated intake artifact",
            "next_action": "USER answers open_questions",
            "gate_required": None,
            "max_attempts": 3,
            "status": "PROPOSED",
        }
        if self.state != "NEEDS_INPUT":
            self.manifest["state"] = "NEEDS_INPUT"
            self.checkpoint()
        self.manifest["handoffs"][packet["handoff_id"]] = packet
        self._audit("HANDOFF", "ORCH", [packet["handoff_id"]], f"escalated to USER: {reason}")
        self.checkpoint()
        return packet

    # -- gates ----------------------------------------------------------------------
    def record_gate(self, gate_id: str, passed: bool, approver: str, detail: str = "") -> dict:
        if passed and gate_id in HUMAN_GATES and not approver.strip():
            raise WorkflowError(f"gate {gate_id} is human-approved and requires a named approver")
        record = {"gate_id": gate_id, "passed": passed, "approver": approver,
                  "detail": detail, "ts": _now()}
        self.manifest["gates"].append(record)
        self._audit("GATE", approver or "ORCH", [gate_id],
                    f"{gate_id} {'PASS' if passed else 'FAIL'}: {detail}")
        self.checkpoint()
        return record

    def require_gate(self, gate_id: str) -> None:
        """Block external/mutating actions without a passing gate record (V8)."""
        if not gate_allows_external(self.manifest, gate_id):
            self._audit("ERROR", "ORCH", [gate_id],
                        f"external action denied: no passing {gate_id} record")
            self.checkpoint()
            raise PermissionError(f"external action requires passing gate {gate_id}")

    # -- handoffs ---------------------------------------------------------------------
    def issue_handoff(self, packet: dict) -> dict:
        """Validate + store a handoff. Duplicate handoff_id replays prior ack (V4)."""
        handoff_id = packet.get("handoff_id")
        existing = self.manifest["handoffs"].get(str(handoff_id)) if handoff_id else None
        if existing is not None:
            self._audit("ACK", str(existing.get("to_role")), [str(handoff_id)],
                        "idempotent replay; prior acknowledgement returned")
            self.checkpoint()
            return existing

        errors = validate_handoff(packet, self.run_dir)
        record = dict(packet)
        if errors:
            record["status"] = "REJECTED"
            record["validation_errors"] = errors
            self.manifest["handoffs"][str(handoff_id)] = record
            self._audit("ERROR", str(packet.get("from_role", "ORCH")),
                        [str(handoff_id)], "rejected: " + "; ".join(errors))
            self.checkpoint()
            return record

        if int(packet["attempt"]) > int(packet["max_attempts"]):
            record["status"] = "BLOCKED"
            self.manifest["handoffs"][str(handoff_id)] = record
            self._audit("TERMINATE", "ORCH", [str(handoff_id)],
                        "attempt exceeds max_attempts; escalated to USER")
            self.escalate_to_user(
                "handoff attempt budget exhausted",
                [f"Decide how to proceed with handoff {handoff_id}"],
            )
            return record

        self.manifest["handoffs"][str(handoff_id)] = record
        self._audit("HANDOFF", str(packet["from_role"]), [str(handoff_id)],
                    f"{packet['from_role']} -> {packet['to_role']} "
                    f"({packet['stage_from']}->{packet['stage_to']})")
        self.checkpoint()
        return record

    def ack_handoff(self, handoff_id: str, decision: str, actor_role: str) -> dict:
        if decision not in {"ACCEPTED", "REJECTED", "BLOCKED"}:
            raise WorkflowError(f"invalid ack decision: {decision}")
        record = self.manifest["handoffs"].get(handoff_id)
        if record is None:
            raise WorkflowError(f"unknown handoff_id: {handoff_id}")
        record["status"] = decision
        record["acked_by"] = actor_role
        self._audit("ACK", actor_role, [handoff_id], f"handoff {decision}")
        self.checkpoint()
        return record

    def require_accepted(self, handoff_id: str) -> dict:
        record = self.manifest["handoffs"].get(handoff_id)
        if record is None or record.get("status") != "ACCEPTED":
            raise WorkflowError(f"handoff {handoff_id} is not ACCEPTED; work must not begin")
        return record


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
