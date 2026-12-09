# HiveSpec — Four-Stage Agent Workflow

Implements `.kilo2/plans/1796819291774-agent-workflow-task-research-development.md`:
task input → research → development → verification & delivery, with a gate
before each stage transition and an evidence matrix backing every claim.

## Layout

- `agent-workflow.json` — workflow definition (4 stages, transitions, terminal states)
- `templates/` — lifecycle artifacts filled per run: `request.md`,
  `approach.md`, `evidence-matrix.csv`, `qa-checklist.md`, `delivery.md`
- `scripts/validate.py` — Stage 4 structural validation gate
- `scripts/pre_output_audit.py` — Stage 4 source-grounding audit gate
- `workflow/catalog.py` — SQLite catalog of runs, artifacts, evidence
- `workflow/runner.py` — stage orchestrator enforcing gates
- `tasks/pilot-task.json` — end-to-end pilot task definition
- `research/<task-id>/` — per-run artifacts (request, approach, evidence, audit report)
- `reports/<task-id>/` — delivery record and final QA checklist
- `tests/` — unit tests for both gates, the catalog, and runner gate logic

## Run

```powershell
python -m unittest discover -s tests -v
python -m workflow.runner --task tasks/pilot-task.json --base .
python scripts/validate.py research/<task-id>
python scripts/pre_output_audit.py research/<task-id>
```

## Gates

- **task-input → research:** approved `request.md` with objective,
  constraints, required outputs, acceptance criteria.
- **research → development:** every evidence-matrix row verified with a
  concrete example; unverified claims stop the run.
- **development → verification-delivery:** every declared deliverable exists.
- **verification-delivery → complete:** structural validation, source
  audit, and the test suite all pass; delivery recorded in `reports/`
  and the SQLite catalog (`catalog.db`, git-ignored).

## Evidence limits

The AxiomHive and Cerberus archives were not present on this machine
(search evidence in `tasks/pilot-task.json` finding 3), so extraction,
manifest verification, in-archive hygiene cleanup, and literal merging of
the archives' CI workflows are blocked. Templates, validators, catalog,
and runner here are new stdlib-only implementations of the plan's
described logic. Demonstrated results from the pilot run are recorded in
`reports/agent-workflow-implementation/delivery.md`; projected benefits
are labeled as such there and are not measured outcomes.
