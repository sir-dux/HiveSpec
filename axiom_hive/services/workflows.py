from datetime import UTC, datetime, timedelta
from typing import Any

from jsonschema.exceptions import ValidationError as JsonSchemaValidationError
from pydantic import ValidationError as PydanticValidationError
from referencing.exceptions import Unresolvable
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from ..domain.audit import record_event
from ..domain.authorization import require_independent_approval, require_operator
from ..domain.errors import AuthorizationError, ConflictError, ValidationError, WorkflowError
from ..domain.fingerprints import fingerprint
from ..domain.json_schema import SchemaValidationError, schema_validator
from ..domain.models import (
    Approval,
    FailureRecord,
    Project,
    StepRun,
    TaskRun,
    Workflow,
    WorkflowStep,
)
from ..extensions import db
from ..schemas.workflow import WorkflowDefinition
from .adapters import (
    ADAPTERS,
    adapter_contract_fingerprint,
    preview_adapter,
    run_adapter,
)


def approval_scope(step_run: StepRun) -> dict[str, Any]:
    step = step_run.workflow_step
    return {
        "task_run_id": step_run.task_run_id,
        "workflow_id": step.workflow_id,
        "workflow_step_id": step.id,
        "workflow_version": step_run.task_run.workflow_version,
        "position": step.position,
        "attempt": step_run.attempt,
        "action": step.action,
        "method": step.method,
        "objective": step.objective,
        "required_role": step.required_role,
        "adapter": step.adapter,
        "adapter_contract": adapter_contract_fingerprint(step.adapter),
        "input_schema": step.input_schema,
        "allow_self_approval": step.allow_self_approval,
        "inputs": step_run.inputs,
        "requested_by": step_run.task_run.requested_by,
    }


class WorkflowService:
    def create_workflow(
        self,
        operator_id: str,
        project_id: str,
        definition: dict[str, Any],
    ) -> Workflow:
        operator = require_operator(operator_id, "create_draft")
        if not db.session.get(Project, project_id):
            raise ValidationError("project not found")
        try:
            validated = WorkflowDefinition.model_validate(definition)
        except PydanticValidationError as exc:
            raise ValidationError(str(exc)) from exc
        for step in validated.steps:
            if step.adapter not in ADAPTERS:
                raise ValidationError(f"adapter {step.adapter!r} is not allowlisted")
            try:
                schema_validator(step.input_schema)
            except SchemaValidationError as exc:
                raise ValidationError(str(exc)) from exc
        workflow = Workflow(
            project_id=project_id,
            name=validated.name,
            purpose=validated.purpose,
            version=1,
            created_by=operator.id,
            definition_author_id=operator.id,
        )
        db.session.add(workflow)
        db.session.flush()
        for position, step in enumerate(validated.steps, start=1):
            db.session.add(
                WorkflowStep(
                    workflow_id=workflow.id,
                    position=position,
                    action=step.action,
                    method=step.method,
                    objective=step.objective,
                    required_role=step.required_role,
                    adapter=step.adapter,
                    input_schema=step.input_schema,
                    allow_self_approval=step.allow_self_approval,
                )
            )
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="workflow.create",
            target_kind="workflow",
            target_id=workflow.id,
            details={"name": workflow.name, "step_count": len(validated.steps)},
        )
        db.session.commit()
        return workflow

    def publish(
        self,
        reviewer_id: str,
        workflow_id: str,
        *,
        expected_draft_revision: int,
        rationale: str,
    ) -> Workflow:
        reviewer = require_operator(reviewer_id, "review")
        workflow = db.session.get(Workflow, workflow_id)
        if workflow is None:
            raise ValidationError("workflow not found")
        if workflow.state != "draft":
            raise ConflictError("only draft workflows can be published")
        if workflow.definition_author_id == reviewer.id:
            raise AuthorizationError(
                "workflow publication requires an independent reviewer"
            )
        if not workflow.steps:
            raise ValidationError("workflow must have steps")
        if not rationale.strip():
            raise ValidationError("publication rationale is required")
        if expected_draft_revision != workflow.draft_revision:
            raise ConflictError(
                "the workflow changed after publication review began"
            )
        updated = (
            db.session.query(Workflow)
            .filter(
                Workflow.id == workflow.id,
                Workflow.state == "draft",
                Workflow.draft_revision == expected_draft_revision,
            )
            .update(
                {Workflow.state: "published"},
                synchronize_session=False,
            )
        )
        if updated != 1:
            db.session.rollback()
            raise ConflictError("workflow draft changed during publication review")
        workflow.state = "published"
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=reviewer.id,
            action="workflow.publish",
            target_kind="workflow",
            target_id=workflow.id,
            details={
                "version": workflow.version,
                "rationale": rationale.strip(),
            },
        )
        db.session.commit()
        return workflow

    def create_revision(
        self,
        operator_id: str,
        workflow_id: str,
    ) -> Workflow:
        operator = require_operator(operator_id, "create_draft")
        source = db.session.get(Workflow, workflow_id)
        if source is None:
            raise ValidationError("workflow not found")
        if source.state != "published":
            raise ConflictError("only a published workflow can be revised")
        next_version = (
            db.session.query(Workflow)
            .filter_by(project_id=source.project_id, name=source.name)
            .with_entities(Workflow.version)
            .order_by(Workflow.version.desc())
            .first()
        )
        revision = Workflow(
            project_id=source.project_id,
            name=source.name,
            purpose=source.purpose,
            version=(next_version.version + 1) if next_version else source.version + 1,
            created_by=operator.id,
            definition_author_id=operator.id,
        )
        db.session.add(revision)
        db.session.flush()
        for source_step in source.steps:
            db.session.add(
                WorkflowStep(
                    workflow_id=revision.id,
                    position=source_step.position,
                    action=source_step.action,
                    method=source_step.method,
                    objective=source_step.objective,
                    required_role=source_step.required_role,
                    adapter=source_step.adapter,
                    input_schema=dict(source_step.input_schema),
                    allow_self_approval=source_step.allow_self_approval,
                )
            )
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="workflow.revision_create",
            target_kind="workflow",
            target_id=revision.id,
            details={
                "source_workflow_id": source.id,
                "source_version": source.version,
                "revision_version": revision.version,
            },
        )
        db.session.commit()
        return revision

    def update_draft(
        self,
        operator_id: str,
        workflow_id: str,
        definition: dict[str, Any],
        *,
        expected_draft_revision: int,
    ) -> Workflow:
        operator = require_operator(operator_id, "create_draft")
        workflow = db.session.get(Workflow, workflow_id)
        if workflow is None:
            raise ValidationError("workflow not found")
        if workflow.state != "draft":
            raise ConflictError("only draft workflows can be edited")
        if workflow.created_by != operator.id and "admin" not in operator.roles:
            raise AuthorizationError(
                "only the workflow author or an admin may edit a draft"
            )
        try:
            validated = WorkflowDefinition.model_validate(definition)
        except PydanticValidationError as exc:
            raise ValidationError(str(exc)) from exc
        for step in validated.steps:
            if step.adapter not in ADAPTERS:
                raise ValidationError(f"adapter {step.adapter!r} is not allowlisted")
            try:
                schema_validator(step.input_schema)
            except SchemaValidationError as exc:
                raise ValidationError(str(exc)) from exc
        if expected_draft_revision != workflow.draft_revision:
            raise ConflictError("the workflow changed after the edit began")
        expected_revision = expected_draft_revision
        claimed = (
            db.session.query(Workflow)
            .filter(
                Workflow.id == workflow.id,
                Workflow.state == "draft",
                Workflow.draft_revision == expected_revision,
            )
            .update(
                {
                    Workflow.draft_revision: expected_revision + 1,
                    Workflow.definition_author_id: operator.id,
                },
                synchronize_session="fetch",
            )
        )
        if claimed != 1:
            db.session.rollback()
            raise ConflictError("workflow draft changed while editing")
        previous = {
            "name": workflow.name,
            "purpose": workflow.purpose,
            "step_count": len(workflow.steps),
        }
        workflow.name = validated.name
        workflow.purpose = validated.purpose
        for step in list(workflow.steps):
            db.session.delete(step)
        db.session.flush()
        for position, step in enumerate(validated.steps, start=1):
            db.session.add(
                WorkflowStep(
                    workflow_id=workflow.id,
                    position=position,
                    action=step.action,
                    method=step.method,
                    objective=step.objective,
                    required_role=step.required_role,
                    adapter=step.adapter,
                    input_schema=step.input_schema,
                    allow_self_approval=step.allow_self_approval,
                )
            )
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="workflow.draft_update",
            target_kind="workflow",
            target_id=workflow.id,
            details={
                "before": previous,
                "after_step_count": len(validated.steps),
            },
        )
        db.session.commit()
        return workflow

    def start_run(
        self,
        requester_id: str,
        workflow_id: str,
        *,
        step_inputs: dict[str, dict[str, Any]] | None = None,
    ) -> TaskRun:
        requester = require_operator(requester_id, "request_execution")
        workflow = db.session.get(Workflow, workflow_id)
        if workflow is None:
            raise ValidationError("workflow not found")
        if workflow.state != "published":
            raise WorkflowError("workflow must be published before a task run starts")
        provided = step_inputs or {}
        if not isinstance(provided, dict):
            raise ValidationError("step inputs must be an object keyed by step position")
        expected_positions = {str(step.position) for step in workflow.steps}
        unexpected_positions = sorted(set(provided) - expected_positions)
        if unexpected_positions:
            raise ValidationError(
                f"step inputs contain unknown positions: {', '.join(unexpected_positions)}"
            )
        step_runs: list[StepRun] = []
        validated_inputs: list[tuple[WorkflowStep, dict[str, Any]]] = []
        for step in workflow.steps:
            inputs = provided.get(str(step.position), {})
            try:
                schema_validator(step.input_schema).validate(inputs)
                preview_adapter(step.adapter, inputs)
            except (
                JsonSchemaValidationError,
                SchemaValidationError,
                Unresolvable,
                WorkflowError,
            ) as exc:
                message = getattr(exc, "message", str(exc))
                raise ValidationError(
                    f"inputs for step {step.position} are invalid: {message}"
                ) from exc
            validated_inputs.append((step, inputs))
        task_run = TaskRun(
            project_id=workflow.project_id,
            workflow_id=workflow.id,
            workflow_version=workflow.version,
            requested_by=requester.id,
            status="awaiting_approval",
            parameters=provided,
        )
        db.session.add(task_run)
        db.session.flush()
        for step, inputs in validated_inputs:
            run = StepRun(
                task_run_id=task_run.id,
                workflow_step_id=step.id,
                position=step.position,
                state="awaiting_approval" if step.position == 1 else "queued",
                inputs=inputs,
            )
            db.session.add(run)
            step_runs.append(run)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=requester.id,
            action="task_run.start",
            target_kind="task_run",
            target_id=task_run.id,
            details={
                "workflow_id": workflow.id,
                "workflow_version": workflow.version,
                "step_count": len(step_runs),
            },
        )
        db.session.commit()
        return task_run

    def approve_step(
        self,
        approver_id: str,
        step_run_id: str,
        *,
        rationale: str,
        decision: str = "approved",
    ) -> Approval:
        step_run = db.session.get(StepRun, step_run_id)
        if step_run is None:
            raise ValidationError("step run not found")
        if step_run.state != "awaiting_approval":
            raise ConflictError("step is not awaiting approval")
        if decision not in {"approved", "rejected"}:
            raise ValidationError("decision must be approved or rejected")
        if not rationale.strip():
            raise ValidationError("approval rationale is required")
        approver = require_independent_approval(
            step_run.task_run.requested_by,
            approver_id,
            allow_self_approval=step_run.workflow_step.allow_self_approval,
        )
        if step_run.workflow_step.required_role not in approver.roles:
            raise AuthorizationError(
                f"step requires role {step_run.workflow_step.required_role!r}"
            )
        predecessor = (
            db.session.query(StepRun)
            .filter(
                StepRun.task_run_id == step_run.task_run_id,
                StepRun.position < step_run.position,
            )
            .order_by(StepRun.position.desc())
            .first()
        )
        if predecessor is not None and predecessor.state != "completed":
            raise WorkflowError("predecessor step must complete before approval")
        scope = fingerprint(approval_scope(step_run))
        approval = Approval(
            step_run_id=step_run.id,
            approving_operator_id=approver.id,
            scope_fingerprint=scope,
            decision=decision,
            rationale=rationale.strip(),
        )
        target_state = "approved" if decision == "approved" else "rejected"
        try:
            updated = (
                db.session.query(StepRun)
                .filter(
                    StepRun.id == step_run.id,
                    StepRun.state == "awaiting_approval",
                )
                .update(
                    {
                        StepRun.state: target_state,
                        StepRun.approved_fingerprint: (
                            scope if decision == "approved" else None
                        ),
                    },
                    synchronize_session="fetch",
                )
            )
        except OperationalError as exc:
            db.session.rollback()
            raise ConflictError("step approval changed during the request") from exc
        if updated != 1:
            db.session.rollback()
            raise ConflictError("step approval state changed")
        db.session.add(approval)
        if decision == "rejected":
            step_run.task_run.status = "rejected"
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=approver.id,
            action=f"step.{decision}",
            target_kind="step_run",
            target_id=step_run.id,
            details={
                "rationale": rationale.strip(),
                "scope_fingerprint": scope,
                "workflow_version": step_run.task_run.workflow_version,
            },
        )
        db.session.commit()
        return approval

    def execute_step(
        self,
        executor_id: str,
        step_run_id: str,
    ) -> StepRun:
        executor = require_operator(executor_id, "execute")
        step_run = db.session.get(StepRun, step_run_id)
        if step_run is None:
            raise ValidationError("step run not found")
        if step_run.state != "approved":
            raise ConflictError("step must be approved before execution")
        current_scope = fingerprint(approval_scope(step_run))
        if current_scope != step_run.approved_fingerprint:
            raise WorkflowError("approval is stale because step scope changed")
        updated = (
            db.session.query(StepRun)
            .filter(
                StepRun.id == step_run.id,
                StepRun.state == "approved",
                StepRun.approved_fingerprint == current_scope,
            )
            .update(
                {
                    StepRun.state: "running",
                    StepRun.started_at: datetime.now(UTC),
                },
                synchronize_session=False,
            )
        )
        if updated != 1:
            db.session.rollback()
            raise ConflictError("step execution state changed")
        step_run.task_run.status = "in_progress"
        db.session.flush()
        db.session.expire(step_run)
        record_event(
            actor_type="software",
            actor_id=None,
            action="step.execution_started",
            target_kind="step_run",
            target_id=step_run.id,
            details={"executor_id": executor.id},
        )
        db.session.commit()

        try:
            result = run_adapter(step_run.workflow_step.adapter, step_run.inputs)
        except (WorkflowError, SQLAlchemyError, OSError, TypeError, ValueError) as exc:
            db.session.rollback()
            step_run = db.session.get(StepRun, step_run_id)
            if step_run is None:
                raise WorkflowError("step run disappeared after execution failure") from exc
            step_run.state = "failed"
            step_run.error = str(exc)
            step_run.completed_at = datetime.now(UTC)
            step_run.task_run.status = "failed"
            db.session.add(
                FailureRecord(
                    project_id=step_run.task_run.project_id,
                    data={
                        "schema_version": "1.0",
                        "error_type": "execution",
                        "location": f"step_run:{step_run.id}",
                        "cause": str(exc),
                        "impact": "The task run remains failed until a reviewed retry.",
                        "recovery_action": "HUMAN_REVIEW",
                        "claim_dependencies_blocked": [],
                    },
                    created_by=step_run.task_run.requested_by,
                )
            )
            db.session.flush()
            record_event(
                actor_type="software",
                actor_id=None,
                action="step.execution_failed",
                target_kind="step_run",
                target_id=step_run.id,
                details={"error": str(exc), "executor_id": executor.id},
            )
            db.session.commit()
            raise WorkflowError(f"adapter execution failed: {exc}") from exc

        step_run.state = "completed"
        step_run.result = result
        step_run.completed_at = datetime.now(UTC)
        next_step = (
            db.session.query(StepRun)
            .filter(
                StepRun.task_run_id == step_run.task_run_id,
                StepRun.position == step_run.position + 1,
                StepRun.attempt == 1,
            )
            .one_or_none()
        )
        if next_step is not None:
            next_step.state = "awaiting_approval"
        else:
            step_run.task_run.status = "completed"
            step_run.task_run.completed_at = datetime.now(UTC)
        db.session.flush()
        record_event(
            actor_type="software",
            actor_id=None,
            action="step.execution_completed",
            target_kind="step_run",
            target_id=step_run.id,
            details={"result": result, "executor_id": executor.id},
        )
        db.session.commit()
        return step_run

    def retry_step(
        self,
        requester_id: str,
        failed_step_run_id: str,
    ) -> StepRun:
        requester = require_operator(requester_id, "request_execution")
        failed = db.session.get(StepRun, failed_step_run_id)
        if failed is None:
            raise ValidationError("step run not found")
        if failed.state != "failed":
            raise ConflictError("only failed steps can be retried")
        if failed.task_run.requested_by != requester.id:
            raise AuthorizationError("only the requesting operator can retry the step")
        latest_attempt = (
            db.session.query(StepRun)
            .filter_by(
                task_run_id=failed.task_run_id,
                position=failed.position,
            )
            .order_by(StepRun.attempt.desc())
            .first()
        )
        if latest_attempt is None or latest_attempt.id != failed.id:
            raise ConflictError("only the latest failed attempt can be retried")
        failed.state = "retry_superseded"
        retry = StepRun(
            task_run_id=failed.task_run_id,
            workflow_step_id=failed.workflow_step_id,
            position=failed.position,
            attempt=(latest_attempt.attempt + 1),
            state="awaiting_approval",
            inputs=failed.inputs,
        )
        failed.task_run.status = "awaiting_approval"
        db.session.add(retry)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=requester.id,
            action="step.retry_requested",
            target_kind="step_run",
            target_id=retry.id,
            details={"prior_step_run_id": failed.id, "attempt": retry.attempt},
        )
        db.session.commit()
        return retry

    def reconcile_interrupted_steps(
        self,
        operator_id: str,
        *,
        older_than_minutes: int = 30,
    ) -> int:
        operator = require_operator(operator_id, "manage")
        if older_than_minutes < 1:
            raise ValidationError("recovery interval must be at least one minute")
        cutoff = datetime.now(UTC) - timedelta(minutes=older_than_minutes)
        interrupted = (
            db.session.query(StepRun)
            .filter(
                StepRun.state == "running",
                StepRun.started_at.is_not(None),
                StepRun.started_at < cutoff,
            )
            .all()
        )
        for step_run in interrupted:
            step_run.state = "failed"
            step_run.error = (
                "Execution was interrupted and reconciled by an administrator. "
                "A fresh retry and approval are required."
            )
            step_run.completed_at = datetime.now(UTC)
            step_run.task_run.status = "failed"
            record_event(
                actor_type="human",
                actor_id=operator.id,
                action="step.execution_reconciled",
                target_kind="step_run",
                target_id=step_run.id,
                details={"cutoff_minutes": older_than_minutes},
            )
        db.session.commit()
        return len(interrupted)
