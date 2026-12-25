import pytest

from axiom_hive.domain.errors import (
    AuthorizationError,
    ConflictError,
    ValidationError,
    WorkflowError,
)
from axiom_hive.domain.models import AuditEvent, Operator, StepRun, TaskRun
from axiom_hive.extensions import db
from axiom_hive.services.adapters import ADAPTERS
from axiom_hive.services.records import RecordService
from axiom_hive.services.workflows import WorkflowService


@pytest.fixture()
def workflow_context(app):
    db.create_all()
    requester = Operator(
        name="Requester",
        roles=["contributor", "executor"],
    )
    approver = Operator(name="Approver", roles=["approver"])
    reviewer = Operator(name="Reviewer", roles=["reviewer"])
    db.session.add_all([requester, approver, reviewer])
    db.session.commit()
    records = RecordService()
    workflows = WorkflowService()
    project = records.create_project(
        requester.id,
        name="Workflow project",
        purpose="Verify approval boundaries.",
    )
    return workflows, requester, approver, reviewer, project


def step_definition(action, objective):
    return {
        "action": action,
        "method": "Record a reviewed, non-destructive local note.",
        "objective": objective,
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
        "allow_self_approval": False,
    }


def create_published_workflow(workflow_context):
    workflows, requester, _approver, reviewer, project = workflow_context
    workflow = workflows.create_workflow(
        requester.id,
        project.id,
        {
            "name": "Two-step review",
            "purpose": "Demonstrate sequential approvals.",
            "steps": [
                step_definition("Scope", "Record the approved scope."),
                step_definition("Review", "Record the review result."),
            ],
        },
    )
    workflows.publish(
        reviewer.id,
        workflow.id,
        expected_draft_revision=workflow.draft_revision,
        rationale="The steps, roles, inputs, and outcomes were reviewed.",
    )
    return workflow


def test_unapproved_step_cannot_execute(workflow_context):
    workflows, requester, _approver, _reviewer, _project = workflow_context
    workflow = create_published_workflow(workflow_context)
    task_run = workflows.start_run(
        requester.id,
        workflow.id,
        step_inputs={
            "1": {"note": "Approved scope"},
            "2": {"note": "Queued review"},
        },
    )
    first = task_run.step_runs[0]

    with pytest.raises(ConflictError, match="approved"):
        workflows.execute_step(requester.id, first.id)

    assert first.state == "awaiting_approval"
    assert db.session.get(TaskRun, task_run.id).status == "awaiting_approval"


def test_invalid_inputs_do_not_leave_a_partial_task_run(workflow_context):
    workflows, requester, _approver, _reviewer, _project = workflow_context
    workflow = create_published_workflow(workflow_context)

    with pytest.raises(ValidationError, match="invalid"):
        workflows.start_run(
            requester.id,
            workflow.id,
            step_inputs={"1": {"unexpected": "value"}},
        )

    assert db.session.query(TaskRun).count() == 0


def test_unknown_step_position_is_rejected(workflow_context):
    workflows, requester, _approver, _reviewer, _project = workflow_context
    workflow = create_published_workflow(workflow_context)

    with pytest.raises(ValidationError, match="unknown positions"):
        workflows.start_run(
            requester.id,
            workflow.id,
            step_inputs={
                "1": {"note": "Scope"},
                "2": {"note": "Review"},
                "999": {"note": "Unrequested step"},
            },
        )


def test_workflow_author_cannot_publish_their_own_definition(workflow_context):
    workflows, requester, _approver, _reviewer, project = workflow_context
    requester.roles = ["contributor", "reviewer", "executor"]
    db.session.commit()
    workflow = workflows.create_workflow(
        requester.id,
        project.id,
        {
            "name": "Self review",
            "purpose": "Test independent publication review.",
            "steps": [step_definition("Scope", "Record scope.")],
        },
    )

    with pytest.raises(AuthorizationError, match="independent reviewer"):
        workflows.publish(
            requester.id,
            workflow.id,
            expected_draft_revision=workflow.draft_revision,
            rationale="The author reviewed their own workflow.",
        )


def test_published_workflow_can_create_next_revision(workflow_context):
    workflows, requester, _approver, reviewer, _project = workflow_context
    workflow = create_published_workflow(workflow_context)

    revision = workflows.create_revision(requester.id, workflow.id)

    assert revision.version == 2
    assert revision.state == "draft"
    assert len(revision.steps) == len(workflow.steps)
    with pytest.raises(ConflictError, match="draft workflows"):
        workflows.publish(
            reviewer.id,
            workflow.id,
            expected_draft_revision=workflow.draft_revision,
            rationale="Already published.",
        )

    workflows.update_draft(
        requester.id,
        revision.id,
        {
            "name": "Revised two-step review",
            "purpose": "A changed bounded revision.",
            "steps": [
                step_definition("Revised scope", "Record the revised scope.")
            ],
        },
        expected_draft_revision=revision.draft_revision,
    )
    assert revision.name == "Revised two-step review"
    assert revision.steps[0].action == "Revised scope"


def test_admin_editor_cannot_publish_their_own_revision(workflow_context):
    workflows, requester, _approver, _reviewer, project = workflow_context
    admin = Operator(name="Editing administrator", roles=["admin"])
    db.session.add(admin)
    db.session.commit()
    workflow = workflows.create_workflow(
        requester.id,
        project.id,
        {
            "name": "Admin edit",
            "purpose": "Test definition authorship after edits.",
            "steps": [step_definition("Original", "Original objective.")],
        },
    )

    workflows.update_draft(
        admin.id,
        workflow.id,
        {
            "name": "Admin edit",
            "purpose": "Changed by administrator.",
            "steps": [step_definition("Changed", "Changed objective.")],
        },
        expected_draft_revision=workflow.draft_revision,
    )

    assert workflow.definition_author_id == admin.id
    with pytest.raises(AuthorizationError, match="independent reviewer"):
        workflows.publish(
            admin.id,
            workflow.id,
            expected_draft_revision=workflow.draft_revision,
            rationale="Admin attempted to publish their own edit.",
        )


def test_stale_draft_revision_cannot_be_published(workflow_context):
    workflows, requester, _approver, reviewer, project = workflow_context
    workflow = workflows.create_workflow(
        requester.id,
        project.id,
        {
            "name": "Stale review",
            "purpose": "Protect the exact reviewed draft.",
            "steps": [step_definition("Original", "Original objective.")],
        },
    )
    reviewed_revision = workflow.draft_revision
    workflows.update_draft(
        requester.id,
        workflow.id,
        {
            "name": "Stale review",
            "purpose": "An updated draft after review began.",
            "steps": [step_definition("Updated", "Updated objective.")],
        },
        expected_draft_revision=reviewed_revision,
    )

    with pytest.raises(ConflictError, match="changed after"):
        workflows.publish(
            reviewer.id,
            workflow.id,
            expected_draft_revision=reviewed_revision,
            rationale="Reviewed the older draft.",
        )


def test_completed_step_cannot_execute_twice(workflow_context):
    workflows, requester, approver, _reviewer, _project = workflow_context
    workflow = create_published_workflow(workflow_context)
    task_run = workflows.start_run(
        requester.id,
        workflow.id,
        step_inputs={
            "1": {"note": "Scope"},
            "2": {"note": "Review"},
        },
    )
    first = task_run.step_runs[0]
    workflows.approve_step(
        approver.id,
        first.id,
        rationale="Approved scope.",
    )
    workflows.execute_step(requester.id, first.id)

    with pytest.raises(ConflictError, match="approved"):
        workflows.execute_step(requester.id, first.id)


def test_requester_cannot_self_approve_when_independence_required(workflow_context):
    workflows, requester, approver, _reviewer, _project = workflow_context
    requester.roles = ["contributor", "approver", "executor"]
    db.session.commit()
    workflow = create_published_workflow(workflow_context)
    task_run = workflows.start_run(
        requester.id,
        workflow.id,
        step_inputs={
            "1": {"note": "Scope"},
            "2": {"note": "Queued review"},
        },
    )

    with pytest.raises(AuthorizationError, match="independent"):
        workflows.approve_step(
            requester.id,
            task_run.step_runs[0].id,
            rationale="Self approval attempt.",
        )

    approval = workflows.approve_step(
        approver.id,
        task_run.step_runs[0].id,
        rationale="Independent scope approval.",
    )
    assert approval.decision == "approved"


def test_changed_inputs_invalidate_existing_approval(workflow_context):
    workflows, requester, approver, _reviewer, _project = workflow_context
    workflow = create_published_workflow(workflow_context)
    task_run = workflows.start_run(
        requester.id,
        workflow.id,
        step_inputs={
            "1": {"note": "Original scope"},
            "2": {"note": "Queued review"},
        },
    )
    first = task_run.step_runs[0]
    workflows.approve_step(
        approver.id,
        first.id,
        rationale="Approval for the original inputs.",
    )
    first.inputs = {"note": "Changed scope without review"}
    db.session.commit()

    with pytest.raises(WorkflowError, match="stale"):
        workflows.execute_step(requester.id, first.id)

    assert first.state == "approved"


def test_changed_adapter_contract_invalidates_existing_approval(workflow_context):
    workflows, requester, approver, _reviewer, _project = workflow_context
    workflow = create_published_workflow(workflow_context)
    task_run = workflows.start_run(
        requester.id,
        workflow.id,
        step_inputs={
            "1": {"note": "Scope"},
            "2": {"note": "Review"},
        },
    )
    first = task_run.step_runs[0]
    workflows.approve_step(
        approver.id,
        first.id,
        rationale="Approved for the original adapter contract.",
    )
    original = ADAPTERS["record_note"]
    replacement = type(original)(
        operation=original.operation,
        input_schema=original.input_schema,
        side_effects=original.side_effects,
        description="Changed adapter contract after approval.",
    )
    ADAPTERS["record_note"] = replacement
    try:
        with pytest.raises(WorkflowError, match="stale"):
            workflows.execute_step(requester.id, first.id)
    finally:
        ADAPTERS["record_note"] = original


def test_remote_workflow_schema_reference_is_rejected_at_definition(
    workflow_context,
):
    workflows, requester, _approver, _reviewer, project = workflow_context
    with pytest.raises(ValidationError, match="references"):
        workflows.create_workflow(
            requester.id,
            project.id,
            {
                "name": "Unsafe reference",
                "purpose": "Reject an external schema reference.",
                "steps": [
                    {
                        "action": "Validate",
                        "method": "Validate against a schema.",
                        "objective": "Avoid external resolution.",
                        "adapter": "record_note",
                        "input_schema": {
                            "$ref": "http://127.0.0.1:9/schema"
                        },
                    }
                ],
            },
        )


def test_bad_nested_schema_is_rejected_before_task_run_is_created(
    workflow_context,
):
    workflows, requester, _approver, reviewer, project = workflow_context
    workflow = workflows.create_workflow(
        requester.id,
        project.id,
        {
            "name": "Nested schema",
            "purpose": "Validate supplied schemas before approval.",
            "steps": [
                {
                    "action": "Validate",
                    "method": "Check one supplied schema.",
                    "objective": "Prevent a stranded execution state.",
                    "adapter": "schema_validation",
                    "input_schema": {"type": "object"},
                }
            ],
        },
    )
    workflows.publish(
        reviewer.id,
        workflow.id,
        expected_draft_revision=workflow.draft_revision,
        rationale="Reviewed the local validation step.",
    )

    with pytest.raises(ValidationError, match="adapter inputs are invalid"):
        workflows.start_run(
            requester.id,
            workflow.id,
            step_inputs={"1": {"schema": {"type": 7}, "data": {}}},
        )
    assert db.session.query(TaskRun).count() == 0


def test_run_advances_only_after_each_step_is_approved_and_executed(workflow_context):
    workflows, requester, approver, _reviewer, _project = workflow_context
    workflow = create_published_workflow(workflow_context)
    task_run = workflows.start_run(
        requester.id,
        workflow.id,
        step_inputs={
            "1": {"note": "Approved scope"},
            "2": {"note": "Approved result"},
        },
    )
    first, second = task_run.step_runs
    assert first.state == "awaiting_approval"
    assert second.state == "queued"

    workflows.approve_step(
        approver.id,
        first.id,
        rationale="Scope is bounded and complete.",
    )
    workflows.execute_step(requester.id, first.id)
    assert second.state == "awaiting_approval"

    workflows.approve_step(
        approver.id,
        second.id,
        rationale="Review result is ready.",
    )
    workflows.execute_step(requester.id, second.id)
    db.session.refresh(task_run)

    assert task_run.status == "completed"
    assert first.result["recorded_note"] == "Approved scope"
    assert second.result["recorded_note"] == "Approved result"
    actor_types = {
        event.actor_type
        for event in AuditEvent.query.filter(AuditEvent.target_kind == "step_run").all()
    }
    assert actor_types == {"human", "software"}


def test_retry_is_a_new_attempt_with_a_new_approval_scope(
    workflow_context, monkeypatch
):
    workflows, requester, approver, _reviewer, _project = workflow_context
    workflow = create_published_workflow(workflow_context)
    task_run = workflows.start_run(
        requester.id,
        workflow.id,
        step_inputs={
            "1": {"note": "Scope"},
            "2": {"note": "Review"},
        },
    )
    first = task_run.step_runs[0]
    workflows.approve_step(
        approver.id,
        first.id,
        rationale="Approved for a validation test.",
    )

    def fail_adapter(_name, _inputs):
        raise WorkflowError("controlled adapter failure")

    monkeypatch.setattr(
        "axiom_hive.services.workflows.run_adapter",
        fail_adapter,
    )

    with pytest.raises(WorkflowError, match="adapter execution failed"):
        workflows.execute_step(requester.id, first.id)
    assert first.state == "failed"

    retry = workflows.retry_step(requester.id, first.id)
    assert retry.attempt == 2
    assert retry.id != first.id
    assert retry.state == "awaiting_approval"
    assert (
        StepRun.query.filter_by(
            task_run_id=task_run.id,
            position=first.position,
        ).count()
        == 2
    )
    with pytest.raises(ConflictError, match="only failed"):
        workflows.retry_step(requester.id, first.id)
