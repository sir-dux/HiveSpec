from typing import Any

from flask import current_app
from pydantic import ValidationError as PydanticValidationError

from ..domain.audit import record_event
from ..domain.authorization import require_operator
from ..domain.errors import ValidationError, WorkflowError
from ..domain.models import Evaluation, Project
from ..extensions import db
from ..schemas.evaluation import EvaluationRequest


def _fixture_evaluator(data: dict[str, Any], rubric: dict[str, Any]) -> tuple[str, dict]:
    candidate = data.get("candidate_output")
    if not isinstance(candidate, str):
        raise WorkflowError("fixture evaluation requires candidate_output text")
    expected = rubric.get("expected_output")
    scores = {}
    if expected is not None:
        scores["exact_match"] = 1.0 if candidate == expected else 0.0
    return candidate, scores


class EvaluationService:
    def run_fixture(
        self,
        operator_id: str,
        project_id: str,
        request: dict[str, Any],
    ) -> Evaluation:
        if not current_app.config["EVALUATIONS_ENABLED"]:
            raise WorkflowError("model evaluation pipeline is disabled by configuration")
        operator = require_operator(operator_id, "create_draft")
        if not db.session.get(Project, project_id):
            raise ValidationError("project not found")
        try:
            validated = EvaluationRequest.model_validate(request)
        except PydanticValidationError as exc:
            raise ValidationError(str(exc)) from exc
        if validated.provider != "fixture":
            raise ValidationError(
                "the initial MVP supports only the local fixture evaluator"
            )
        output, scores = _fixture_evaluator(
            validated.input_data,
            validated.rubric,
        )
        evaluation = Evaluation(
            project_id=project_id,
            model_identifier=validated.model_identifier,
            prompt_reference=validated.prompt_reference,
            input_data=validated.input_data,
            output=output,
            rubric=validated.rubric,
            scores=scores,
            provenance={
                "provider": "fixture",
                "network_accessed": False,
                "automatic_promotion": False,
                "schema_version": validated.schema_version,
            },
            created_by=operator.id,
        )
        db.session.add(evaluation)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="evaluation.request",
            target_kind="evaluation",
            target_id=evaluation.id,
            details={
                "model_identifier": evaluation.model_identifier,
                "provider": "fixture",
                "network_accessed": False,
            },
        )
        record_event(
            actor_type="software",
            actor_id=None,
            action="evaluation.recorded",
            target_kind="evaluation",
            target_id=evaluation.id,
            details={"review_state": evaluation.review_state},
        )
        db.session.commit()
        return evaluation

    def review(
        self,
        reviewer_id: str,
        evaluation_id: str,
        *,
        state: str,
        notes: str,
    ) -> Evaluation:
        reviewer = require_operator(reviewer_id, "review")
        if state not in {"approved", "rejected"}:
            raise ValidationError("evaluation review state must be approved or rejected")
        if not notes.strip():
            raise ValidationError("evaluation review notes are required")
        evaluation = db.session.get(Evaluation, evaluation_id)
        if evaluation is None:
            raise ValidationError("evaluation not found")
        if evaluation.review_state != "pending":
            raise ValidationError("evaluation has already been reviewed")
        evaluation.review_state = state
        evaluation.review_notes = notes.strip()
        evaluation.reviewed_by = reviewer.id
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=reviewer.id,
            action="evaluation.review",
            target_kind="evaluation",
            target_id=evaluation.id,
            details={"state": state, "notes": notes.strip()},
        )
        db.session.commit()
        return evaluation
