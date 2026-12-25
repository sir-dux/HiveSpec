import json

from axiom_hive.domain.models import (
    CodeGenerationRecord,
    CoordinationRecord,
    FailureRecord,
    Hypothesis,
    Operator,
    SourceIndex,
)
from axiom_hive.extensions import db


def _token(client):
    with client.session_transaction() as session:
        return session["_csrf_token"]


def test_web_project_and_approval_flow(client):
    db.create_all()
    admin = Operator(name="Administrator", roles=["admin"])
    approver = Operator(name="Approver", roles=["approver"])
    executor = Operator(name="Executor", roles=["executor"])
    reviewer = Operator(name="Reviewer", roles=["reviewer"])
    db.session.add_all([admin, approver, executor, reviewer])
    db.session.commit()
    client.get("/")
    with client.session_transaction() as session:
        session["operator_id"] = admin.id
        session["_authenticated_operator_id"] = admin.id
        session["_session_version"] = admin.session_version

    project_response = client.post(
        "/projects",
        data={
            "_csrf_token": _token(client),
            "name": "Web workflow",
            "purpose": "Exercise the reviewed web flow.",
        },
    )
    assert project_response.status_code == 302
    project_id = project_response.headers["Location"].rstrip("/").split("/")[-1]
    source_index = client.post(
        f"/projects/{project_id}/source-index",
        data={
            "_csrf_token": _token(client),
            "record": json.dumps(
                {
                    "title": "Supplied fixture",
                    "locator": "fixture://web",
                    "provenance": "internal_record",
                    "currency": "Supplied for this test",
                    "methodology": "executed_test",
                    "relevance": "Direct",
                    "limitations": [],
                    "support_fidelity": "explicit",
                    "repository_visibility": "not_supplied",
                    "access_status": "available",
                    "recorded_at": "2026-01-01T00:00:00Z",
                }
            ),
        },
    )
    assert source_index.status_code == 302
    hypothesis = client.post(
        f"/projects/{project_id}/hypotheses",
        data={
            "_csrf_token": _token(client),
            "record": json.dumps(
                {
                    "statement": "The exact approval blocks execution changes.",
                    "scope": "Local workflow service.",
                }
            ),
        },
    )
    assert hypothesis.status_code == 302
    failure = client.post(
        f"/projects/{project_id}/failures",
        data={
            "_csrf_token": _token(client),
            "record": json.dumps(
                {
                    "error_type": "validation",
                    "location": "web fixture",
                    "cause": "Intentional test error record.",
                    "impact": "No dependent execution started.",
                    "recovery_action": "HUMAN_REVIEW",
                }
            ),
        },
    )
    assert failure.status_code == 302
    code_generation = client.post(
        f"/projects/{project_id}/code-generation",
        data={
            "_csrf_token": _token(client),
            "record": json.dumps(
                {
                    "objective": "Bounded test change",
                    "target_repository": "axiom-hive",
                    "steps": [
                        {
                            "action": "Test route",
                            "method": "Post a validated record",
                            "objective": "Verify the interface",
                        }
                    ],
                }
            ),
        },
    )
    assert code_generation.status_code == 302
    coordination = client.post(
        f"/projects/{project_id}/coordination",
        data={
            "_csrf_token": _token(client),
            "section": "A",
            "title": "Initial topic",
            "body": "A bounded interface check.",
            "references": "[]",
            "unresolved": "Release authority is not supplied.",
        },
    )
    assert coordination.status_code == 302
    assert SourceIndex.query.count() == 1
    assert Hypothesis.query.count() == 1
    assert FailureRecord.query.count() == 1
    assert CodeGenerationRecord.query.count() == 1
    assert CoordinationRecord.query.count() == 1

    workflow_payload = {
        "name": "One-step web approval",
        "purpose": "Record one reviewed local note.",
        "steps": [
            {
                "action": "Record scope",
                "method": "Record an approved local note.",
                "objective": "Preserve the exact approval scope.",
                "required_role": "approver",
                "adapter": "record_note",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "note": {"type": "string", "minLength": 1},
                    },
                    "required": ["note"],
                    "additionalProperties": False,
                },
            }
        ],
    }
    workflow_response = client.post(
        f"/projects/{project_id}/workflows",
        data={
            "_csrf_token": _token(client),
            "workflow": json.dumps(workflow_payload),
        },
    )
    assert workflow_response.status_code == 302
    workflow_id = workflow_response.headers["Location"].rstrip("/").split("/")[-1]
    with client.session_transaction() as session:
        session["operator_id"] = reviewer.id
        session["_authenticated_operator_id"] = reviewer.id
        session["_session_version"] = reviewer.session_version
    published = client.post(
        f"/workflows/{workflow_id}/publish",
        data={
            "_csrf_token": _token(client),
            "expected_draft_revision": "0",
            "rationale": "The route, adapter, and approval role were reviewed.",
        },
    )
    assert published.status_code == 302
    with client.session_transaction() as session:
        session["operator_id"] = admin.id
        session["_authenticated_operator_id"] = admin.id
        session["_session_version"] = admin.session_version
    started = client.post(
        f"/workflows/{workflow_id}/runs",
        data={
            "_csrf_token": _token(client),
            "step_inputs": json.dumps({"1": {"note": "Bounded scope"}}),
        },
    )
    assert started.status_code == 302
    task_run_id = started.headers["Location"].rstrip("/").split("/")[-1]

    task_response = client.get(f"/task-runs/{task_run_id}")
    assert task_response.status_code == 200
    from axiom_hive.domain.models import TaskRun

    task_run = db.session.get(TaskRun, task_run_id)
    step_id = task_run.step_runs[0].id

    with client.session_transaction() as session:
        session["operator_id"] = approver.id
        session["_authenticated_operator_id"] = approver.id
        session["_session_version"] = approver.session_version
    approved = client.post(
        f"/step-runs/{step_id}/approve",
        data={
            "_csrf_token": _token(client),
            "decision": "approved",
            "rationale": "The exact step scope is approved.",
        },
    )
    assert approved.status_code == 302

    with client.session_transaction() as session:
        session["operator_id"] = executor.id
        session["_authenticated_operator_id"] = executor.id
        session["_session_version"] = executor.session_version
    executed = client.post(
        f"/step-runs/{step_id}/execute",
        data={"_csrf_token": _token(client)},
    )
    assert executed.status_code == 302
    db.session.refresh(task_run)
    assert task_run.status == "completed"
    assert Operator.query.count() == 4
