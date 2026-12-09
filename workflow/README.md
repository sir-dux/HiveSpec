# workflow/ — S0–S7 Multi-Agent Workflow (Input → Research → Development)

Implements `.kilo/plans/1796819202341-multi-agent-workflow-plan.md` (deliverables D1–D5).
Stdlib-only Python. The sibling four-stage implementation (`workflow/runner.py`,
`workflow/catalog.py`, `scripts/`) sharing this package directory is documented
in the root `README.md` and was left unchanged except for merging
`workflow/__init__.py` exports.

## Layout

| Path | Contents | Plan § |
|---|---|---|
| `orchestrator.py` | ORCH state machine, checkpointing, gate records, handoff issue/ack (idempotent), bounded back-edges, USER escalation, external-action gate enforcement | §4, §6, §7, §9 |
| `validator.py` | Packet schema/hash validation, evidence-matrix validation, join-barrier and G3 traceability checks, intake G0 check, manifest/audit validation | §6, §7, §9 |
| `schemas/handoff.schema.json`, `schemas/run-manifest.schema.json` | JSON Schema contracts for packets and manifests | §6, §7 |
| `templates/` | Task brief, acceptance criteria, unknowns, research plan, evidence-matrix header, dev plan, implementation notes, QA report, delivery note | §4, §7 |
| `pilot.py` | Scripted S0–S7 pilot (deterministic role functions through the real APIs) | §11 step 8, D5 |
| `__main__.py` | CLI: `init`, `validate`, `pilot` | §11 |
| `../.kilo/agent/{ORCH,INTAKE,RESEARCH,VERIFY,ARCH,DEV,QA}.md` | Role cards (pre-existing, preserved) | §3, D2 |
| `../runs/pilot-multi-agent-workflow/run-001/` | Pilot run package: all S0–S7 artifacts, `run-manifest.json`, `audit-log.jsonl` | D5 |
| `../tests/test_workflow.py` | Scenarios V1–V10 | §12 |

## Run

```powershell
python -m unittest discover -s tests -v
python -m workflow pilot --base runs
python -m workflow validate runs/pilot-multi-agent-workflow/run-001
python -m workflow init --base runs --task-id my-task --run-id run-001
```

## Demonstrated results (MEASURED, this workspace)

- Full test discovery: `Ran 21 tests ... OK` — 11 pre-existing concurrent
  suites (`test_audit`, `test_catalog`, `test_runner_gates`, `test_validate`)
  plus 10 new scenarios in `tests/test_workflow.py` covering V1–V10
  (V1 executes the pilot in a subprocess; the nested run reports
  `OK (skipped=1)` for its own V1 guard).
- Pilot CLI: `python -m workflow pilot --base runs` created
  `runs/pilot-multi-agent-workflow/run-001`; `python -m workflow validate`
  on it printed `VALID`.
- Pilot manifest records passing gates G0, G1, G3, G4, G5, G6 and 3 accepted
  handoffs; final state `DONE`. The delivery note lists gates passed at
  writing time (G0–G5, before G6 acceptance was recorded).

## Projected benefits (PROJECTION — not measured)

Reduced dropped/ambiguous handoffs, fewer unsourced claims entering
development, and repeatable pause/resume are **expected** from the packet,
independent-verification, and checkpoint mechanisms respectively (plan §13).
No autonomous-agent quality is demonstrated: pilot role functions are
scripted. Replace projections with pilot metrics before asserting them.

## Evidence basis (public examples; see plan §1 for full table)

- E1 OpenAI Agents SDK orchestration (Triage → Billing/Refund handoffs vs.
  manager-owned agents-as-tools): https://developers.openai.com/api/docs/guides/agents/orchestration
  — shows control transfer vs. retained final-answer ownership; supports the
  hybrid ownership rule in `orchestrator.py`.
- E2 LangGraph interrupts (`approval_node` + `interrupt()`, checkpointer +
  thread ID, `Command(resume=...)`): https://docs.langchain.com/oss/python/langgraph/interrupts
  — shows pause-for-approval with persisted state; supports gate checkpointing.
- E3 LangGraph durable execution (resume from last recorded state without
  reprocessing): https://docs.langchain.com/oss/python/langgraph/durable-execution
  — supports idempotent resume in `Workflow.resume`.
- E4 AutoGen Swarm (Travel Agent → Flights Refunder / `user` handoffs):
  https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/swarm.html
  — shows explicit human handoff target; supports `escalate_to_user`.
- E5 AutoGen termination conditions (`MaxMessageTermination`,
  `TimeoutTermination`, `HandoffTermination`, `ExternalTermination`):
  https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/termination.html
  — shows explicit run-termination conditions; supports bounded back-edges.

## Limits

- The AxiomHive/Cerberus ZIP archives were not present in this workspace
  when the plan was written or implemented (plan §0); no claim here depends
  on their contents. Inventory them per plan §11 step 1 if supplied.
- JSON Schemas in `schemas/` are contracts; enforcement is by the stdlib
  validators in `validator.py`, not by a third-party JSON Schema engine.
