# Architecture overview

## Purpose

Axiom Hive is a local reference workspace for evidence-aware project records and governed task
runs. It stores source text, supported claims, separate interpretation, uncertainty, correction
history, workflow definitions, approvals, execution results, and audit history.

```text
Jinja forms / Click commands
          |
        services
          |
role checks + typed validation + approval fingerprint checks
          |
      SQLAlchemy
          |
SQLite + append-only audit controls
```

The web and CLI layers call the same service classes. Authorization and record rules are not held
only in templates or model-generated instructions.

## Modules

| Module | Responsibility |
| --- | --- |
| `domain/models.py` | Stable records, relationships, states, and identifiers |
| `domain/authorization.py` | Local role capabilities and independent-approval checks |
| `domain/audit.py` | Validated human/software event creation |
| `domain/fingerprints.py` | Canonical JSON hashes for exact approval scope |
| `schemas/` | Strict Pydantic models for exchange and schema generation |
| `services/records.py` | Project, evidence, claim, correction, review, and classification operations |
| `services/workflows.py` | Workflow publication, task steps, approvals, and execution state |
| `services/adapters.py` | Allowlisted local operations and dry-run previews |
| `services/evaluations.py` | Optional local fixture evaluation and human review |
| `services/operators.py` | Local bootstrap and administrator-managed profiles |
| `web/routes.py` | CSRF-protected forms and server-rendered views |
| `cli.py` | Migration, profile, integrity, export, and backup commands |

## Record boundaries

Source material, evidence, interpretation, verification state, model output, human decisions, and
software events use separate fields or record types. A model output cannot change a claim or
evidence status. Source-quality indexes keep provenance, currency, method, relevance, limitations,
and support fidelity distinct. Hypotheses keep supporting and non-confirming evidence, assumptions,
contradictions, risks, and review disposition. Correcting a claim creates a replacement and marks
the prior claim as superseded.

SQLite triggers reject updates and deletion of audit events and prevent modification of evidence
source fields. Verification notes and state can change through the review service, which creates a
human audit event.

## Workflow authority boundary

1. A contributor creates a draft definition with an action, method, objective, required role,
   allowlisted adapter, and JSON input contract.
2. An independent reviewer publishes the definition with a recorded rationale.
3. A requesting operator supplies all step inputs.
4. Each step moves to `awaiting_approval` only when predecessors are complete.
5. An authorized approver records a decision for the exact definition and input fingerprint.
6. An execution-capable operator may run the approved adapter. A changed definition or input makes
   the approval stale.
7. The operation records a software result, and the next step becomes ready for approval.
8. Failures create a preserved failed attempt. A retry is a new attempt with fresh approval.

## Local limitations

Profiles require password authentication, signed sessions, role checks, and an eight-hour local
session limit. SQLite and the current request flow still target a trusted local single-machine
deployment. Multi-user concurrency across hosts, external identity, password recovery, rate
limiting, HTTPS deployment, secret distribution, network policy, retention, privacy
classification, and production access control are not established.
