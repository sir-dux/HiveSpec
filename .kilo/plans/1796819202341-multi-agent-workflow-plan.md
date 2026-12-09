# Multi-Agent Workflow Plan: Input → Research → Development

## 0. Purpose, scope, and evidence limits

**Objective.** Specify an implementable multi-agent workflow that moves a task through three top-level stages — **Input**, **Research**, and **Development** — with named role owners, explicit sequential/parallel handoffs, required inputs, expected outputs, approval gates, resumable state, and validation criteria.

**In scope for this plan**

- Role mandates, permissions, and separation of duties.
- Stage model, gates, state transitions, and failure/recovery behavior.
- Handoff packet contract and artifact layout.
- Parallelization rules and join/merge ownership.
- Implementation and validation checklists for a follow-up implementation agent.

**Out of scope for this planning step**

- No source-code implementation is performed by this plan.
- Runtime selection, model selection, and storage-backend selection are decided by the defaults in §14 unless changed by the user.

**Evidence limit (verified locally).** At planning time, the workspace root listing showed only `.git/`, `.kilo/`, and `.kilo2/`; `git status` showed branch `main` with no commits; `ls -R .kilo` showed only `plans/` and `.gitignore`. Therefore, claims in the preceding prompt about the two ZIP archives (file counts, sizes, module contents) are **not verified against files in this workspace** and are not used as factual premises below. If the archives are later provided, §11 step 1 (inventory) must be run before adapting this workflow to them.

---

## 1. Evidence basis: publicly documented examples

Each row cites a concrete public example, states what it shows, and draws only the design consequence that example directly supports. These examples demonstrate patterns in their named frameworks; they do **not** demonstrate results in this workspace.

| # | Public source | Concrete example shown | What the example shows | Design consequence adopted here |
|---|---|---|---|---|
| E1 | OpenAI Agents SDK, “Orchestration and handoffs” — https://developers.openai.com/api/docs/guides/agents/orchestration | A Triage agent with `handoffs=[billing_agent, handoff(refund_agent)]`; contrasted with `agent.as_tool()` where a manager keeps ownership of the reply | Handoffs transfer control to a specialist; “agents as tools” keeps a manager accountable for the final answer. The guide also advises narrow specialists and splitting only when the contract changes | Hybrid ownership: stage work is handed off sequentially, but the Orchestrator retains final user-facing answer ownership (§2, §6) |
| E2 | LangGraph, “Interrupts” — https://docs.langchain.com/oss/python/langgraph/interrupts | `approval_node` calls `interrupt("Do you approve this action?")`; state is saved via a checkpointer using a thread ID; resumption uses `Command(resume=...)` | Execution can pause for external/approval input and resume from persisted state; approval before critical actions is a named use case | Every gate (§4) persists a checkpoint before pausing and resumes by ID; approval is required before mutating/external actions (§9) |
| E3 | LangGraph, “Durable execution” — https://docs.langchain.com/oss/python/langgraph/durable-execution | A workflow saves progress at key points and resumes from the last recorded state after interruption or failure without reprocessing completed steps | Completed stage outputs must be checkpointed and treated as idempotent on resume | Checkpoint after each stage and gate; resume reuses completed artifact IDs instead of re-running stages (§7, §12) |
| E4 | AutoGen, “Swarm” — https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/swarm.html | A Travel Agent hands off to a Flights Refunder specialist, and agents may hand off to `"user"` for human interaction; the next speaker is selected from the most recent `HandoffMessage` | A handoff message can explicitly target a human when the agent cannot proceed | `USER` is a first-class handoff target for `NEEDS_INPUT` and approvals (§6) |
| E5 | AutoGen, “Termination” — https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/termination.html | Built-in conditions include `MaxMessageTermination`, `TokenUsageTermination`, `TimeoutTermination`, `HandoffTermination`, and `ExternalTermination`; conditions can be combined with AND/OR | Runs require explicit termination conditions so loops cannot continue indefinitely | Every loop/back-edge has a mandatory max-attempts condition and an external stop (§6, §9) |

---

## 2. Definitions (normative)

| Term | Precise meaning in this workflow |
|---|---|
| Task | A user request with one owner, one definition of done, and one artifact manifest. |
| Run | One execution instance of a task. A task may have multiple runs; each run has a unique `run_id`. |
| Stage | A named step S0–S7 (§4) with exactly one accountable role owner. |
| Artifact | A versioned file (or file set) produced by a stage and referenced by path + content hash in the manifest. Chat prose is not an artifact. |
| Handoff | A validated packet (§6) transferring stage ownership from one role to the next. A handoff is complete only on receiver `ACCEPTED` acknowledgement. |
| Gate | A recorded pass/fail decision at a stage boundary. A gate may be automated (schema/evidence checks) or human-approved. |
| Owner | The role accountable for producing the stage artifact and issuing the outgoing handoff. “Owner” is operational accountability only; this plan makes no legal ownership or liability claim. |
| Shard | A parallel sub-unit of identical role instances (e.g., Researcher shard per research question; Developer shard per disjoint file set). Shards never share write ownership. |
| Checkpoint | The persisted run state after a stage or gate, sufficient to resume without re-running completed stages (pattern E3). |

**Ownership rule (from E1).** Stage *work* ownership transfers by handoff. Final user-facing communication ownership remains with the Orchestrator unless a gate explicitly routes the user to `USER` input handling (pattern E4).

---

## 3. Roles

Split roles only where the contract (inputs, permissions, or acceptance criteria) changes (pattern E1). Minimum viable set: ORCH, INTAKE, RESEARCH, VERIFY, ARCH, DEV, QA.

| Role ID | Mandate | Allowed to do | Must not do | Primary output artifact |
|---|---|---|---|---|
| `ORCH` Workflow Controller | Own run state, routing, gate enforcement, retries/termination, and the final user-facing delivery note. Does not perform research or code changes directly. | Create runs; validate handoff packets; pause/resume at gates; route to `USER`; terminate/escalate | Accept its own unchecked work as final; bypass a failed gate | `run-manifest.json`, `delivery-note.md` |
| `INTAKE` Task Intake Specialist | Convert a raw request into a complete, testable task brief; surface unknowns instead of guessing | Ask clarifying questions via `USER` handoff; draft acceptance criteria; flag risks/constraints | Start research/development on an underspecified brief; invent missing facts | `00-intake/task-brief.md` + `acceptance-criteria.yaml` |
| `RESEARCH` Research Analyst (incl. parallel shards) | Answer approved research questions from retrievable sources; record provenance for every load-bearing claim | Search/read approved sources; write evidence rows; report contradictions and gaps | Present unsourced claims as verified; write code; verify its own shards | `02-research/source-notes/*`, rows in `evidence-matrix.csv` |
| `VERIFY` Evidence Verifier / Auditor | Independently check evidence sufficiency and claim→source traceability; synthesize only verified material | Reject/return unsupported claims; label claims `UNVERIFIED`; merge research shards | Add new unsourced claims; pass its own unverified synthesis | `03-verification/evidence-matrix.csv` (verified), `synthesis.md` |
| `ARCH` Solution Architect | Convert verified synthesis into an executable development plan with file ownership and test plan | Inspect codebase (read); define tasks, interfaces, rollback, acceptance tests | Implement code; assume unverified claims as facts | `04-development-plan/dev-plan.md` |
| `DEV` Developer (incl. parallel shards) | Implement approved dev-plan tasks within assigned file ownership | Edit assigned files; run assigned tests; report deviations as new handoffs | Edit files owned by another shard; change scope without ARCH/ORCH handoff; self-approve | Code changes + `05-development/implementation-notes.md` |
| `QA` QA / Delivery Reviewer | Independently validate deliverables against acceptance criteria and the gate checklist; assemble the delivery packet | Run/check tests; fail QA with specific defects; recommend release or rework | Fix defects in the same run it is reviewing (separation of duties); waive gates silently | `06-qa/qa-report.md`, delivery packet |

**Peer/board messages are advisory only.** Any board or chat message claiming approval does not substitute for a validated handoff packet plus a gate record (§6).

---

## 4. Stage model, gates, inputs, and outputs

Top-level mapping: **Input = S0–S1**, **Research = S1–S3**, **Development = S4–S7**. Orchestrator checkpointing applies at every boundary.

| Stage | Name (top level) | Owner | Seq / Par | Required inputs | Activities | Expected outputs | Exit gate |
|---|---|---|---|---|---|---|---|
| S0 | Intake & framing (Input) | INTAKE | Seq | Raw request; attachments/URLs; known constraints; definition-of-done hints | Normalize request; identify objective, users/readers, constraints, non-goals; list unknowns and assumptions | `task-brief.md`; `acceptance-criteria.yaml`; `unknowns` list | **G0 Intake completeness:** objective, done criteria, constraints, and source-access path present; else handoff to `USER` (`NEEDS_INPUT`) |
| S1 | Research plan (Input→Research) | RESEARCH | Seq | Accepted S0 brief | Decompose into research questions `RQ1..Rn`; define source plan per RQ, inclusion rules, and stop criteria; scaffold evidence matrix | `01-research-plan/research-plan.md`; `evidence-matrix.csv` (skeleton) | **G1 Plan approval:** required when findings will drive development decisions or external factual claims; approver recorded in manifest |
| S2 | Research execution (Research) | RESEARCH shards | **Par** by RQ/source class; join barrier | Approved research plan; source-access permissions | Each shard retrieves sources, extracts claim-level notes with locators, records contradictions verbatim | `02-research/source-notes/*`; evidence rows with provenance | Join check: every `RQ` has ≥1 source note or an explicit `NO_SOURCE_FOUND` row |
| S3 | Verification & synthesis (Research) | VERIFY (synthesis by RESEARCH, checked by VERIFY) | Seq (independent of S2 authors) | All S2 notes; evidence matrix | Verify each row (source exists, locator resolves, claim matches source); merge duplicates/conflicts; write synthesis claim-by-claim | Verified `evidence-matrix.csv`; `03-verification/synthesis.md`; gap list | **G3 Evidence sufficiency:** every load-bearing claim is `VERIFIED` with citation, or labeled `UNVERIFIED` and excluded from S4 assumptions; else loop to S2 or `USER` |
| S4 | Development plan (Development) | ARCH | Seq | Verified synthesis; codebase inventory; acceptance criteria | Produce task breakdown, file-ownership map, interface changes, test plan, rollback note | `04-development-plan/dev-plan.md` | **G4 Plan approval:** required before any mutating or external action (pattern E2) |
| S5 | Development (Development) | DEV shards | Seq, or **Par** only across disjoint file sets | Approved dev plan; ownership map | Implement assigned tasks; run assigned unit tests; log deviations | Changes; `05-development/implementation-notes.md`; test output refs | Per-task ack to ORCH; no shard edits another shard’s files |
| S6 | QA & review (Development) | QA | Seq, independent | Diff/change list; acceptance criteria; test outputs | Execute/check acceptance tests; trace each criterion → evidence; list defects with severity | `06-qa/qa-report.md` (`PASS`/`FAIL` + defects) | **G5 QA pass:** all blocking criteria pass; failures loop to S5 (bounded, §9) |
| S7 | Delivery & closeout (Development) | ORCH with QA packet | Seq | QA `PASS`; artifact manifest | Assemble delivery note: what changed, evidence basis, verification performed, residual risks/gaps, artifact index | `07-delivery/delivery-note.md`; final `run-manifest.json` | **G6 Acceptance:** human or requester acceptance recorded; run state `DONE` or `DONE_WITH_GAPS` |

### State machine

`RECEIVED → INTAKE_REVIEW → READY_FOR_RESEARCH → RESEARCHING → VERIFYING → SYNTHESIZED → DEV_PLANNING → DEVELOPING → QA → DELIVERY → DONE`

Side states: `NEEDS_INPUT` (handoff to `USER`), `BLOCKED`, `FAILED_RETRYABLE`, `FAILED_TERMINAL`, `CANCELLED`, `DONE_WITH_GAPS` (accepted with explicitly listed unverified items).

Back-edges (all bounded by max-attempts, pattern E5): `VERIFYING→RESEARCHING`, `QA→DEVELOPING`, `DEVELOPING→DEV_PLANNING` (scope change), any stage `→NEEDS_INPUT`.

---

## 5. Flow diagram

```mermaid
flowchart TD
    U[User request] --> S0[S0 Intake — INTAKE]
    S0 -->|G0 pass| S1[S1 Research plan — RESEARCH]
    S0 -->|incomplete| UI1[USER: NEEDS_INPUT]
    UI1 --> S0
    S1 -->|G1 approved| S2[S2 Research shards — RESEARCH ×N]
    S2 --> JB{Join barrier}
    JB --> S3[S3 Verify & synthesize — VERIFY]
    S3 -->|G3 gaps| S2
    S3 -->|G3 pass| S4[S4 Dev plan — ARCH]
    S4 -->|G4 approved| S5[S5 Develop — DEV shards]
    S5 --> S6[S6 QA — QA]
    S6 -->|G5 fail, bounded| S5
    S6 -->|G5 pass| S7[S7 Delivery — ORCH]
    S7 --> DONE[DONE / DONE_WITH_GAPS]
```

Parallel edges exist only inside S2 (research shards) and S5 (disjoint developer shards). All other transitions are sequential handoffs. Every edge returns an acknowledgement to ORCH (§6).

---

## 6. Handoff protocol (normative)

A handoff is a validated packet referencing artifacts — never raw chat history pasted forward. This keeps context bounded and makes acceptance checkable.

**Packet fields (JSON):**

```json
{
  "handoff_id": "uuid",
  "task_id": "string",
  "run_id": "string",
  "from_role": "INTAKE",
  "to_role": "RESEARCH | DEV | QA | VERIFY | ARCH | ORCH | USER",
  "stage_from": "S0",
  "stage_to": "S1",
  "attempt": 1,
  "inputs": [{"path": "00-intake/task-brief.md", "sha256": "..."}],
  "acceptance_criteria_ref": "00-intake/acceptance-criteria.yaml",
  "decisions": ["..."],
  "open_questions": ["..."],
  "risks": ["..."],
  "constraints": {"allowed_tools": [], "denied_tools": [], "external_writes_require_gate": true},
  "expected_output": "string",
  "next_action": "string",
  "gate_required": "G1",
  "max_attempts": 3,
  "status": "PROPOSED"
}
```

**Rules**

1. **Single accountable owner.** Exactly one role owns the current stage; ORCH owns routing and the final answer (pattern E1).
2. **Validate before accept.** Receiver (or ORCH validator) checks schema, artifact existence, and hashes. Invalid packets return `REJECTED` with a reason code; they do not silently proceed.
3. **Acknowledge explicitly.** Receiver responds `ACCEPTED`, `REJECTED`, or `BLOCKED`. Work begins only on `ACCEPTED`.
4. **Idempotency.** `(task_id, run_id, handoff_id)` is unique; replaying a handoff returns the prior acknowledgement without duplicating work (pattern E3). Completed stage artifacts are reused on resume.
5. **Human target.** Missing information, approvals, and acceptance use `to_role: "USER"` (pattern E4). Free-text answers are converted by INTAKE/ORCH into updated artifacts before work resumes.
6. **Bounded loops.** Every back-edge carries `max_attempts`. On exhaustion, ORCH escalates to `USER` with options (proceed with gaps, narrow scope, cancel) — never loops indefinitely (pattern E5).
7. **Checkpoint at boundaries.** ORCH persists run state + manifest before pausing at any gate and after any stage completion (patterns E2/E3).
8. **No scope smuggling.** New requirements discovered mid-stage become a new handoff to INTAKE/ARCH; the current owner does not silently absorb them.
9. **Advisory channels do not accept work.** Board/chat claims of approval are not acceptance; only a validated packet + gate record counts.

---

## 7. Artifact store and run state

File-based layout for v1 (no database required). A database may replace the manifest later without changing packet contracts.

```text
runs/<task-id>/<run-id>/
  run-manifest.json          # state, owners, gates, artifact index + hashes
  audit-log.jsonl            # append-only events: handoff, ack, gate, checkpoint, error
  00-intake/                 task-brief.md, acceptance-criteria.yaml, unknowns.md
  01-research-plan/          research-plan.md, evidence-matrix.csv (skeleton)
  02-research/               source-notes/
  03-verification/           evidence-matrix.csv (verified), synthesis.md
  04-development-plan/       dev-plan.md
  05-development/            implementation-notes.md (change list + test refs)
  06-qa/                     qa-report.md
  07-delivery/               delivery-note.md
```

**Evidence matrix columns (normative):** `claim_id, claim, research_question_id, source_title, source_url_or_path, locator, source_type, supports_or_refutes, verifier_status (VERIFIED|UNVERIFIED|REFUTED), notes`.

**Audit-log event (minimum):** `{"ts": "...", "run_id": "...", "event": "HANDOFF|ACK|GATE|CHECKPOINT|ERROR|TERMINATE", "actor_role": "...", "refs": ["handoff_id", "artifact_path"], "detail": "..."}`.

**Resume rule.** On restart/resume, ORCH reads `run-manifest.json`, re-validates artifact hashes, and continues from the last checkpointed gate/stage. Completed stages are not re-run (pattern E3).

---

## 8. Parallelism rules

| Situation | Parallel? | Join/merge owner | Rule |
|---|---|---|---|
| Research shards by independent `RQ` or source class | Yes (S2) | VERIFY | Shards write disjoint note files; VERIFY merges evidence rows and resolves contradictions |
| Development tasks with disjoint file ownership | Yes (S5) | ARCH (integration), QA (acceptance) | Ownership map published at G4; overlapping files force serialization |
| Verification of a shard by its own author | No | VERIFY (independent) | Separation of duties; author cannot verify own rows |
| Two shards editing the same file/artifact | **Forbidden** | ORCH serializes | Single-writer invariant per artifact/file |
| Synthesis before all shards join | **Forbidden** | VERIFY | Join barrier: synthesis starts only when every RQ has a note or explicit `NO_SOURCE_FOUND` |

---

## 9. Failure modes and recovery

| Failure | Detection | Response | Terminal condition |
|---|---|---|---|
| Missing/ambiguous intake info | G0 checklist | Handoff to `USER` with specific questions; state `NEEDS_INPUT` | User cancels or narrows scope |
| Source inaccessible / not found | S2 note records failure; join check | Record `NO_SOURCE_FOUND`; VERIFY decides sufficiency at G3 | Claim stays `UNVERIFIED`; excluded from S4 or run ends `DONE_WITH_GAPS` |
| Conflicting evidence | VERIFY comparison | Both positions cited in synthesis; decision recorded with rationale; unresolved conflict → `USER` if load-bearing | `DONE_WITH_GAPS` with conflict disclosed |
| Invalid handoff packet / missing artifact | Schema/hash validation (§6 rule 2) | `REJECTED` to sender with reason code; sender fixes and re-issues with new `attempt` | Attempt limit → escalate to `USER` |
| Tool/service failure mid-stage | Error event in audit log | Checkpoint last good state; retry stage idempotently (§6 rule 4); do not repeat completed shards | Repeated failure → `FAILED_RETRYABLE` → `USER` decision or `FAILED_TERMINAL` |
| QA failures | G5 | Bounded loop QA→DEV with defect list; QA re-checks only affected criteria + regression set | Attempt limit → `USER` chooses fix/narrow/cancel; never silently waive |
| Unauthorized/external action requested | Gate policy (G1/G4/G6) | Pause at gate (pattern E2); require recorded approval before proceeding | No approval → action not taken; run continues read-only or ends `BLOCKED` |
| Context/handoff too large | Packet size check | Pass artifact references + short summary, not raw transcripts (§6) | Receiver rejects oversized packets |

**Security/governance constraints.** Least-privilege tool allowlists per role (recorded in each packet); secrets/credentials are never written to artifacts or audit logs; external writes, deployments, purchases, and messages to third parties require an explicit gate record. This plan makes no claim about legal ownership or liability of outputs.

---

## 10. Deliverables and how each serves the objective

| # | Deliverable (asset) | Objective served |
|---|---|---|
| D1 | This workflow specification (roles, stages, gates, contracts) | Single normative reference every agent executes against |
| D2 | Role cards (§3) implementable as agent definitions | Removes ambiguity about who owns, may, and must not do each stage |
| D3 | Artifact templates + schemas (brief, evidence matrix, handoff packet, manifest, QA report) | Makes handoffs machine-checkable and resumable |
| D4 | Validator (schema + hash + gate-completeness checks) in the target repo’s existing stack | Enforces §6/§9 rules instead of relying on prose compliance |
| D5 | One pilot run package (all S0–S7 artifacts for a real low-risk task) | Demonstrates the workflow end-to-end and produces measured results (§13) |

---

## 11. Implementation checklist for the executing agent (ordered)

1. **Inventory.** List the target workspace/repo contents (file names/types only needed); record which stack, agent framework, and test conventions already exist. If the two prompt-referenced archives are supplied at this point, inventory them here and adapt mappings in §4 to their actual files — do not assume prompt metadata.
2. **Create templates/schemas** (§7 columns and §6 packet) as version-controlled files; add JSON Schema for packets and manifest.
3. **Create role definitions** for ORCH, INTAKE, RESEARCH, VERIFY, ARCH, DEV, QA with §3 allow/deny lists (e.g., `.kilo/agent/<role>.md` if implementing in Kilo; equivalent config in other runtimes).
4. **Implement ORCH state machine** (§4 states/back-edges), checkpointing (§7), gate pauses, and `USER` routing.
5. **Implement handoff validation + acknowledgement** (§6 rules 2–5) and the audit log.
6. **Implement validators:** evidence-matrix completeness (every load-bearing claim traced), gate records present, artifact hashes match manifest.
7. **Run the validation scenarios** in §12; fix defects before any pilot.
8. **Execute one pilot run** on a low-risk task requiring both external research and a small code change; retain the full artifact package as D5.
9. **Hardening pass:** attempt-limit tuning, packet-size limits, and denial tests for unauthorized actions (§9). Record measured results (§13) — do not promote projections to results.

---

## 12. Validation plan

| ID | Scenario | Setup | Expected result |
|---|---|---|---|
| V1 | Happy path | Complete brief; accessible sources; small dev task | S0→S7 completes; every gate recorded; delivery note traces each criterion to evidence |
| V2 | Incomplete intake | Brief missing objective/done criteria | G0 fails; packet to `USER`; no research starts |
| V3 | Invalid handoff | Packet with missing artifact/hash mismatch | `REJECTED` with reason code; sender re-issues |
| V4 | Duplicate handoff replay | Resend same `handoff_id` after crash | Prior ack returned; no duplicated stage work/artifacts |
| V5 | Resume after gate pause | Pause at G4; restart process; resume | Run continues from checkpoint; completed S0–S3 artifacts reused unchanged |
| V6 | Parallel research merge | Two shards return overlapping/conflicting rows | VERIFY merges, marks conflict, synthesis cites both or escalates |
| V7 | Loop bound | QA fails repeatedly | After `max_attempts`, QA→DEV loop stops; escalation packet to `USER` |
| V8 | Unauthorized action | DEV shard attempts external write without G4 record | Blocked by gate policy; audit-log event recorded |
| V9 | Unverified claim leakage | S3 synthesis contains claim without verified row | G3 fails or claim labeled `UNVERIFIED` and excluded from S4 assumptions |
| V10 | Traceability audit | Randomly sample delivery-note claims | Each traces to verified evidence row or dev-task acceptance test |

**Exit criteria for the workflow itself:** V1–V10 pass on the pilot stack; D5 package complete; §13 measured results recorded.

---

## 13. Outcomes: projections vs. demonstrated results

**Demonstrated results (MEASURED).** None yet. No pilot run has been executed in this workspace, and the workspace contained no implementation or archives at planning time (§0). No benefit is claimed as achieved.

**Projected benefits (PROJECTION — not measured).** If implemented as specified, the packet/ack protocol (§6) is expected to reduce dropped or ambiguous handoffs; independent verification (§3–§4) is expected to reduce unsourced load-bearing claims entering development; checkpointing (§7) is expected to make pauses/resumes repeatable. Each projection must be replaced by pilot measurements (handoff rejection count, unverified-claim count at G3, resume success/failure) before being reported as a result.

---

## 14. Defaults and open decisions

| Decision | Default adopted in this plan | Change procedure |
|---|---|---|
| Runtime/agent framework | Tool-agnostic specification; first implementation via the host environment’s native agent definitions (e.g., Kilo `.kilo/agent/*.md`) | Substitute an adapter mapping §3 roles/§6 packets to the chosen framework (patterns E1/E4/E5 are framework-documented) |
| State storage | File-based manifest + JSONL audit log (§7) | Replace with a database only behind the same packet/manifest contract |
| Human approver identity | The requesting user, recorded per gate | Record a named approver role in the manifest if delegation is required |
| Retention of run artifacts | Retain with the task package | Apply the target organization’s retention policy at closeout (S7) |
| Models/tool assignments per role | Unspecified; least-privilege allowlists per packet | Assign in role definitions during §11 step 3 |

Open items above do not block implementation of D1–D4; they must be resolved before the pilot at §11 step 8 only where they affect that pilot’s stack.

---

## References

- OpenAI Agents SDK — Orchestration and handoffs: https://developers.openai.com/api/docs/guides/agents/orchestration (E1)
- LangGraph — Interrupts: https://docs.langchain.com/oss/python/langgraph/interrupts (E2)
- LangGraph — Durable execution: https://docs.langchain.com/oss/python/langgraph/durable-execution (E3)
- AutoGen — Swarm: https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/swarm.html (E4)
- AutoGen — Termination: https://microsoft.github.io/autogen/stable/user-guide/agentchat-user-guide/tutorial/termination.html (E5)

---

## 15. Gap analysis (2026-12-09): Verification Check objectives vs implemented checks

**Scope assumption.** Primary objectives are this plan's §4 gates (G0–G6), §6 handoff rules, §7 resume, §9 failure modes, and §12 scenarios V1–V10. Primary implementation under review: `workflow/validator.py`, `workflow/orchestrator.py`, `workflow/pilot.py`, `tests/test_workflow.py`. Secondary cross-check: the concurrent four-stage layer (`scripts/validate.py`, `scripts/pre_output_audit.py`, `workflow/runner.py`), because both layers claim Stage-4 verification duties. Verdicts: DIRECT = check validates the stated outcome; PARTIAL = validates a structural proxy only; MISALIGNED = check/test measures something else; MISSING = objective has no check; UNTESTED = code exists, no test exercises it.

| # | Objective (source) | Implemented check (location) | Verdict | Discrepancy |
|---|---|---|---|---|
| A1 | G0: brief complete **and meaningful** (§4 S0) | `check_intake_complete` nonempty sections + `statement:\s*\S+` (`validator.py:181`) | PARTIAL | Nonempty ≠ meaningful (placeholder text passes). Regex accepts `statement: ""` because quotes are `\S`. No test for missing acceptance file or empty-quoted statement |
| A2 | G1/G4/G6 human approval recorded (§4) | `record_gate` requires nonempty approver for human gates (`orchestrator.py:192`) | PARTIAL | Any free-text string passes; no approver identity/authority check. G3/G5 may be recorded with empty approver |
| A3 | Gates are **exit criteria** — stage cannot proceed without pass (§4) | `transition()` checks only `TRANSITIONS` adjacency (`orchestrator.py:138`) | **MISSING enforcement** | INTAKE_REVIEW→READY_FOR_RESEARCH, QA→DELIVERY, DELIVERY→DONE all succeed with zero gate records. Pilot calls validators manually (`pilot.py`), so enforcement is by caller discipline, not the state machine |
| A4 | Sequential stages; NEEDS_INPUT only pauses (§4, §6 rule 5) | `TRANSITIONS["NEEDS_INPUT"]` includes DELIVERY (`orchestrator.py:35`) | MISALIGNED | NEEDS_INPUT acts as a shortcut bypassing intermediate gates, not just a pause |
| A5 | G5: QA passes criterion-by-criterion (§4 S6) | No qa-report validator; pilot subprocess-runs tests and self-writes PASS + G5 (`pilot.py` S6) | PARTIAL | Test-suite pass is directly checked, but per-criterion traceability in `qa-report.md` is never validated; QA→DELIVERY does not require G5 (see A3) |
| A6 | G6 acceptance before DONE (§4 S7) | `transition("DONE")` needs no G6 record (`orchestrator.py:34`) | MISSING | DONE_WITH_GAPS also never requires the gaps list it is defined by |
| B1 | Single accountable stage owner (§3, §6 rule 1) | No stage→owner map exists; `write_artifact(owner_role=...)` accepts any string (`orchestrator.py:123`) | MISSING | Any role can write any stage artifact; ownership is honor-system |
| B2 | Packet bound to this run/stage (§6 rule 2) | `validate_handoff` checks fields/enums/hashes (`validator.py:36`) | PARTIAL | Never compares `task_id`/`run_id` to the manifest, never checks `from_role` owns `stage_from` or `stage_to` matches current state; empty `inputs` list passes even for stages §4 defines required inputs for |
| B3 | Schema contract (§6, §11 step 2) | `workflow/schemas/*.json` exist; test only `json.loads` them (`test_workflow.py:184`) | MISALIGNED | Schemas are never consumed by code — drift between schema and validator is unchecked. Python `bool` also passes `isinstance(attempt, int)` (`validator.py:63`) |
| B4 | attempt > max_attempts ⇒ BLOCKED + escalate (§6 rule 6) | Validator flags it first (`validator.py:67`); BLOCKED branch at `orchestrator.py:232` | MISALIGNED (dead code) | Packet is REJECTED before the BLOCKED/escalation branch can run; branch is unreachable |
| B5 | Idempotent replay (§6 rule 4, V4) | Replay by `handoff_id` returns stored record (`orchestrator.py:214`) | PARTIAL | Same ID with a *different* payload silently returns the old ack (no divergence check); V4 test replays the identical packet only |
| B6 | Ack by the receiving role (§6 rule 3) | `ack_handoff` accepts any `actor_role` (`orchestrator.py:250`) | PARTIAL | `actor_role != to_role` is accepted; `require_accepted` exists but no caller/transition enforces it |
| B7 | Bounded loops on **every** back-edge (§6 rule 6, V7) | `BACK_EDGES` = 3 edges, counters in manifest (`orchestrator.py:46`) | PARTIAL | Loops routed via NEEDS_INPUT (A4) are unbounded; `max_attempts` is a per-call parameter the caller can raise each time, not stored policy. V7 covers only QA→DEVELOPING |
| C1 | G3: source exists, locator resolves, claim matches source (§4 S3) | VERIFIED rows need nonempty `source_url_or_path` + `locator` (`validator.py:118`) | PARTIAL | Presence only. Test fixture `https://example.invalid/doc` (`test_workflow.py:38`) passes as VERIFIED — by the evidence, resolvability and claim⇔source entailment are **not** checked anywhere |
| C2 | VERIFIED row completeness (§7 columns) | Only URL+locator required (`validator.py:118`); `claim`, `source_title`, `source_type`, `supports_or_refutes` unchecked | PARTIAL | Empty claim text and free-text stance values pass; `find_conflicts` only recognizes exact `supports`/`refutes` (`validator.py:154`) |
| C3 | Join barrier: every RQ covered or explicit NO_SOURCE (§8, V6) | `check_join_barrier` (`validator.py:131`) | PARTIAL | Sentinel row counts by `claim_id` alone — its status/notes/RQ are ignored, so an abuse row passes; an RQ row with empty claim text counts as covered. Not wired into any transition |
| C4 | Conflicts merged or escalated before synthesis (§8, V6) | `find_conflicts` (`validator.py:145`) | **MISSING consumption** | Detects only identical normalized claim text with opposite stance (paraphrase conflicts missed) and **no gate/pilot code calls it** — test-only function |
| C5 | V9: unverified claims excluded from downstream (§4 G3) | Synthesis IDs matching `C\d+` regex must be VERIFIED (`validator.py:168`) | PARTIAL | Prose claims without IDs, ranges (`C1-C5`), and lowercase ids escape; `dev-plan.md` assumptions are never scanned, so an UNVERIFIED claim can enter S4 without a citation ID |
| C6 | V10: delivery claims trace to verified rows (§12) | Test asserts `"C1-C5" in delivery` and IDs in synthesis (`test_workflow.py:91`) | MISALIGNED | Delivery note is never passed through `check_synthesis_traceability`; the test checks a range substring the checker itself would not parse. Objective (per-claim trace) ≠ test (substring presence) |
| C7 | V1 happy path (§12) | Scripted pilot + asserts its own gate records (`test_workflow.py:82`) | CIRCULAR (partial) | Pilot writes the records the test then asserts; independent value comes only from the subprocess test-suite run and `validate()` hash check |
| D1 | Resume reuses checkpoints; corrupt run rejected (§7, V5) | `resume()` validates hashes first (`orchestrator.py:91`) | PARTIAL/UNTESTED | Code is direct, but V5 resumes in-process with no crash simulation and no tampered-hash rejection test |
| D2 | `validate_run_dir` ⇒ run integrity (§7) | Field presence, registered hashes, audit JSON parse (`validator.py:212`) | PARTIAL | State enum unvalidated (bogus state passes); unregistered files ignored; missing `audit-log.jsonl` passes; no per-state required-artifact completeness (a RECEIVED-only run validates); gate/handoff/counter shapes unchecked |
| E1 | Oversized handoff ⇒ rejected (§9) | No size limit anywhere | MISSING | No constant, no rejection path, no test |
| E2 | Mid-stage tool failure ⇒ checkpoint + idempotent retry (§9) | Checkpoint exists; no error-retry helper | MISSING | No implementation or test of failure-mid-stage recovery |
| E3 | Source inaccessible ⇒ NO_SOURCE_FOUND flow (§9) | Sentinel convention (C3) | PARTIAL | Convention exists; weakened by C3 abuse cases; no resolvability check (C1) |
| F1 | Cross-layer Stage-4 audit (`.kilo2` plan Stage 4) | `scripts/pre_output_audit.py:32` expects columns `status`+`example`; S0–S7 matrix has `verifier_status`+`locator` (`validator.py:20`) | MISALIGNED | `audit_run` on the pilot matrix flags every row (`status` blank). The two verification layers reject each other's evidence schema |
| F2 | Structural validation (§9 layer 1) | `scripts/validate.py:94` counts ≥4 `- [` lines | PARTIAL | Counts unchecked boxes too; section-filled is nonempty-proxy (same class as A1) |
| F3 | Runner Stage-1 explicit human approval (`.kilo2` plan Stage 1) | Runner fills approver default `"task requester"` and marks approved unconditionally (`runner.py:90`) | MISALIGNED | Writing the template's Approval section is treated as approval; no human act is checked |
| F4 | Runner Stage-4 tests must pass (`.kilo2` plan Stage 4) | `_run_tests` returns pass=True when no `tests/` dir exists (`runner.py:44`) | MISALIGNED | Absence of tests vacuously satisfies the gate (exit criteria call for test output, not skip-as-pass) |

**Directly covered (no gap):** hash/missing-input rejection (V3, `validator.py:76`); duplicate `claim_id` and status-enum rejection (`validator.py:112`); missing locator on VERIFIED rows; ID-cited unverified claim in synthesis (V9); QA back-edge bound (V7); `require_gate` API denial + audit event (V8 — at API level only, see A3); intake section nonemptiness (structural half of G0).

**Residual by-design limit (state, don't hide):** claim⇔source semantic entailment cannot be validated by stdlib structural checks. Closing C1 fully requires either a recorded human VERIFY attestation per row (machine-checkable attestation presence) or a model-based judge (out of scope here). The corrective tasks below therefore target *attestation + resolvability*, not entailment.

### Corrective implementation tasks (ordered, for an implementation-capable agent)

1. **Wire gates into `transition()`** (A3, A4, A6): define edge→gate requirements (→READY_FOR_RESEARCH needs G0 pass + `check_intake_complete` clean; →RESEARCHING needs G1; VERIFYING→SYNTHESIZED needs G3 validator clean recorded; →DEVELOPING needs G4; QA→DELIVERY needs G5; →DONE/DONE_WITH_GAPS needs G6). Remove NEEDS_INPUT→DELIVERY/DONE shortcuts or subject them to the same requirements. Store per-edge `max_attempts` policy in code constants, not caller parameters (B7).
2. **Bind packets to run/stage/owner** (B1, B2, B6): add `STAGE_OWNERS` map; `validate_handoff` takes the manifest and rejects task/run mismatch, non-owner `from_role`, and `stage_from` inconsistent with current state; `ack_handoff` requires `actor_role == to_role`; divergent-payload replay (same ID, different body hash) ⇒ REJECTED conflict (B5).
3. **Fix validator edge cases** (A1, B3, B4, C2, C3): reject `statement: ""`/`''`; exclude `bool` from int checks; require nonempty `claim`/`source_title`/`source_type` and enum `supports_or_refutes` for VERIFIED rows; sentinel counts only with `verifier_status=UNVERIFIED` + `NO_SOURCE_FOUND` in notes + matching RQ; covered RQ requires nonempty claim. Resolve B4 by checking attempt-budget before generic rejection so BLOCKED+escalate is reachable, with a test.
4. **Consume conflicts/join barrier at G3** (C3, C4): G3 pass requires `check_join_barrier` clean **and** `find_conflicts` empty or a recorded resolution in synthesis; wire both into pilot S3.
5. **Generalize traceability** (C5, C6): apply citation checking to `synthesis.md`, `dev-plan.md`, **and** `delivery-note.md`; expand ranges (`C1-C5`) into IDs; rewrite V10 to assert per-claim verification of delivery-note citations instead of substring presence.
6. **Harden `validate_run_dir`** (D2): validate state enum and manifest field types; require audit log when state ≠ RECEIVED; check per-state required artifacts; decide unregistered-file policy (error) and record it.
7. **Close §9 gaps** (E1, E2): packet size limit constant + rejection reason code; `fail_stage()` helper that checkpoints + audits ERROR for mid-stage exceptions, with a simulated-failure resume test (D1).
8. **Align the two layers** (F1–F4): pick one evidence schema — recommended: add `example` to the S0–S7 matrix (locator-derived) or teach `pre_output_audit.py` to accept `verifier_status`/`locator` — and add a cross-layer test running `audit_run` on the pilot matrix. Runner: require explicit approver value (no default self-attestation); `tests_skipped` must not pass Stage 4 without a recorded waiver gate.
9. **Add negative-enforcement tests**: transition without gates blocked (each edge in task 1); NEEDS_INPUT shortcut blocked; other-run packet rejected; divergent replay rejected; bogus manifest state invalid; DONE-claiming run missing stage artifacts invalid; delivery-note unverified citation fails; sentinel-abuse row fails join barrier; empty-quoted criteria statement fails G0; oversized packet rejected; subprocess crash + tampered-hash resume raises.
10. **Re-validate**: full `python -m unittest discover -s tests` passes; regenerate pilot into a **fresh** base dir (`Workflow.create` rejects existing runs — do not overwrite `runs/pilot-multi-agent-workflow/run-001` in place); `python -m workflow validate <new-run>` prints `VALID`; `python scripts/pre_output_audit.py <pilot research dir>` passes on the aligned schema. Update `workflow/README.md` measured results; keep projections labeled.

**Out of scope:** network fetching of sources in unit tests (URL syntax/local-path existence only, task 3); machine semantic entailment (see residual limit above); extracting/auditing the two ZIP archives (still absent from this workspace).

