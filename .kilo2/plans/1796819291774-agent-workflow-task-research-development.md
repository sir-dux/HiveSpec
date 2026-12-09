# Agent Workflow Plan: Task Input → Research → Development

## Objective

Define and build an agent workflow that takes a task as input, performs
evidence-grounded research, then executes development, producing auditable
assets (documents, code, datasets) at each stage.

## Operating principles (from task requirements)

1. Execute exactly what the task requires; keep the active workflow running;
   add no unrelated work, framing, or commentary.
2. Support every factual claim with a concrete, documented example showing
   what happened; draw only conclusions the evidence supports.
3. Describe actions and outcomes neutrally; no personal opinions, no
   unsupported interpretations, no claims about ownership or liability.
4. Direct development/deployment toward assets that build knowledge,
   generate value, and support profitability; state what each deliverable
   produces and how it serves the objective.
5. Label expected benefits (projections) separately from demonstrated
   results (measured outcomes).

## Evidence base and limits

- **Demonstrated (from provided file manifests):** AxiomHive provides
  `pre_output_audit.py`, `docs/pre_output_audit_checklist.template.json`,
  and test suites (`test_pre_output_audit.py`, `test_workspace.py`,
  `test_catalog_engine.py`) — examples of claim/output-level audit in
  operation. Cerberus provides `scripts/validate.py`,
  `templates/evidence-matrix.csv`, `templates/qa-checklist.md`, and
  `minimal_service/af_workflow.py` — examples of artifact-level validation
  and a staged research lifecycle (`request` → `approach` →
  `evidence-matrix` → `qa-checklist` → `delivery`).
- **Evidence limit:** only directory metadata is available; file contents
  are unverified. Archive extraction is therefore Prerequisite Task 1, and
  no claim below depends on uninspected file contents.

## Workflow stages

### Stage 1 — Task Input

- **Input:** task statement (text or file dropped into an intake location).
- **Process:** normalize into a structured task record: objective,
  constraints, required outputs, evidence standards. No execution before
  the record validates.
- **Output asset:** `request.md` task record (adopted from Cerberus
  `templates/request.md` pattern). Serves the objective by fixing scope
  before any work begins, preventing drift.
- **Gate:** explicit human approval of the task record (AxiomHive
  principle: explicit approval, preserved user control).

### Stage 2 — Research

- **Input:** approved task record.
- **Process:** gather sources (codebase, documents, public sources);
  record each claim against its source in an evidence matrix; draft an
  approach artifact before any development.
- **Output assets:** `approach.md` (Cerberus pattern) and
  `evidence-matrix.csv` mapping claims → sources → examples.
  Serve the objective by making every later statement traceable to a
  documented example, per Principle 2.
- **Gate:** evidence-matrix review; claims without a supporting example
  are removed or marked unverified, not carried forward.

### Stage 3 — Development

- **Input:** approved approach + evidence matrix.
- **Process:** implement only what the task record requires; write code,
  documents, or datasets as specified; run existing test suites
  (AxiomHive: 4 root suites; Cerberus: 6 suites across
  `minimal_service/test_*` and `tests/test_*`).
- **Output asset:** deliverable code/documents plus test output.
  Serves the objective by converting research into a usable, value-bearing
  asset rather than commentary.
- **Gate:** tests pass; failures return the work to this stage, not
  forward.

### Stage 4 — Verification and Delivery

- **Input:** development outputs.
- **Process:** run both verification layers — Cerberus structural
  validation (`scripts/validate.py`, `qa-checklist.md`) and AxiomHive
  source-grounding audit (`pre_output_audit.py` with
  `pre_output_audit_checklist.template.json`); persist the run as a
  catalog record via AxiomHive `workspace.py`/`catalog_engine.py`.
- **Output assets:** `delivery.md` delivery record, audit report,
  catalog entry. Serve the objective by producing a queryable, auditable
  record of what was done and what evidence supports it.
- **Gate:** both validation layers pass before delivery is recorded.

## Integration mapping

| Workflow need | AxiomHive component | Cerberus component |
|---|---|---|
| Task intake record | — | `templates/request.md` |
| Research planning | — | `templates/approach.md`, `docs/af-workflow.md` |
| Evidence tracking | `docs/UNSOURCED_STATEMENT_VERIFICATION_POLICY.md` | `templates/evidence-matrix.csv` |
| Structural validation | — | `scripts/validate.py`, `templates/qa-checklist.md` |
| Output audit | `pre_output_audit.py`, checklist template | — |
| Persistence | `workspace.py`, `catalog_engine.py`, `catalog.db` | `research/`, `reports/` lifecycle folders |
| Governance | `AGENTS.md`, principle specs | `docs/ETHICS_RESEARCH_STANDARD.md`, `docs/methodology.md` |

## Expected benefits vs demonstrated results

- **Demonstrated:** both archives already contain working examples of the
  individual mechanisms above (audit scripts, validation scripts, staged
  lifecycle templates, test suites) as listed in the manifests.
- **Projected (not yet demonstrated):** that combining them into one
  four-stage workflow reduces rework, increases audit coverage, or
  improves delivery consistency. These require a measured pilot run
  (Stage 4 validation metrics) before being asserted as results.

## Ordered tasks for implementation

1. Extract both archives into the workspace; verify manifests against
   actual contents; retire hygiene flags (tracked `__pycache__`,
   `catalog.db`, duplicate root docs, root-level `mcp-call_*.json`).
2. Adopt Cerberus lifecycle templates as Stage 1–2 artifacts
   (`request.md`, `approach.md`, `evidence-matrix.csv`).
3. Wire Stage 4 gate: run `scripts/validate.py` and
   `pre_output_audit.py` on every delivery artifact.
4. Map lifecycle folders (`research/`, `reports/`) onto AxiomHive
   catalog nodes so runs become queryable records.
5. Standardize CI: merge Cerberus workflows
   (`cerberus-ci.yml`, `finish-cerberus.yml`, `release.yml`) into
   AxiomHive's `ci.yml`, keeping timeout/setup-failure tests.
6. Pilot: one end-to-end task through all four stages; record gate
   pass/fail and test outcomes as the first demonstrated results.

## Validation plan

- Stage gates: no stage begins without prior gate approval recorded.
- Evidence check: every delivered claim traces to an `evidence-matrix.csv`
  row with a concrete example.
- Regression: full test suites of both archives pass after integration.
- Audit check: `pre_output_audit.py` report attached to each delivery.

## Out of scope

- Fine-tuning/GGUF export pipeline (`ml/scripts/`) — separate track;
  validated delivery artifacts may later feed `ml/data/`.
- Frontend consolidation (Jinja views vs Vercel `web/`) — decide after
  the backend workflow pilot passes.
