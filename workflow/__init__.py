"""Agent workflow packages.

Two implementations share this package directory:
- ``catalog`` / ``runner``: four-stage workflow (task input -> research ->
  development -> verification & delivery), see root README.md.
- ``orchestrator`` / ``validator`` / ``pilot``: S0-S7 role-based workflow
  (Input -> Research -> Development) per
  .kilo/plans/1796819202341-multi-agent-workflow-plan.md.
"""

from .orchestrator import LoopExhausted, Workflow, WorkflowError
from .validator import (
    check_intake_complete,
    check_join_barrier,
    check_synthesis_traceability,
    find_conflicts,
    gate_allows_external,
    validate_evidence_matrix,
    validate_handoff,
    validate_run_dir,
)

__all__ = [
    "catalog",
    "runner",
    "LoopExhausted",
    "Workflow",
    "WorkflowError",
    "check_intake_complete",
    "check_join_barrier",
    "check_synthesis_traceability",
    "find_conflicts",
    "gate_allows_external",
    "validate_evidence_matrix",
    "validate_handoff",
    "validate_run_dir",
]
