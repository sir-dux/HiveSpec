# Task Request

## Objective
Implement the four-stage agent workflow (task input, research, development, verification-delivery) defined in .kilo2/plans/1796819291774-agent-workflow-task-research-development.md

## Constraints
- Python standard library only; no external dependencies
- No stage proceeds until the previous stage gate passes
- Every factual claim carries a concrete example in the evidence matrix

## Required outputs
- agent-workflow.json with verification-delivery stage
- templates/ lifecycle artifacts
- scripts/validate.py and scripts/pre_output_audit.py gates
- workflow/catalog.py SQLite catalog and workflow/runner.py
- tests/, .github/workflows/ci.yml, README.md
- reports/agent-workflow-implementation/delivery.md pilot record

## Acceptance criteria
- agent-workflow.json defines four stages with transitions to complete/stop
- Unit tests for validate, audit, catalog, and runner gates pass
- Pilot run completes with both Stage 4 gates passing
- Delivery record separates demonstrated results from projections

## Evidence standards

Every factual claim in later artifacts must trace to a row in
evidence-matrix.csv carrying a concrete example.

## Approval

- Approved by: user
- Basis: In-session instruction: Implement the plan above.
- Status: approved
