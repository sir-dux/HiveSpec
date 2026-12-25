from datetime import UTC, datetime
from typing import Any

from pydantic import TypeAdapter
from pydantic import ValidationError as PydanticValidationError

from ..domain.audit import record_event
from ..domain.authorization import require_operator
from ..domain.errors import ValidationError
from ..domain.fingerprints import fingerprint
from ..domain.models import (
    Claim,
    ClaimEvidence,
    ClassificationRecord,
    CodeGenerationRecord,
    CoordinationRecord,
    Correction,
    Evaluation,
    Evidence,
    FailureRecord,
    Project,
    ProjectRequirement,
    Review,
    StepRun,
    TaskRun,
    Workflow,
)
from ..domain.models import Hypothesis as HypothesisModel
from ..domain.models import SourceIndex as SourceIndexModel
from ..extensions import db
from ..schemas import (
    CodeGenerationRequest,
    HypothesisRecord,
    ProjectRequirements,
    SourceIndexRecord,
    StructuredFailure,
)


class RecordService:
    def create_project(self, operator_id: str, *, name: str, purpose: str) -> Project:
        operator = require_operator(operator_id, "create_draft")
        if not name.strip():
            raise ValidationError("project name is required")
        project = Project(
            name=name.strip(), purpose=purpose.strip(), owner_operator_id=operator.id
        )
        db.session.add(project)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="project.create",
            target_kind="project",
            target_id=project.id,
            details={"name": project.name},
        )
        db.session.commit()
        return project

    def add_requirements(
        self, operator_id: str, project_id: str, data: dict[str, Any]
    ) -> ProjectRequirement:
        operator = require_operator(operator_id, "create_draft")
        project = db.session.get(Project, project_id)
        if project is None:
            raise ValidationError("project not found")
        try:
            validated = ProjectRequirements.model_validate(data)
        except PydanticValidationError as exc:
            raise ValidationError(str(exc)) from exc
        version = max((item.version for item in project.requirements), default=0) + 1
        record = ProjectRequirement(
            project_id=project.id,
            version=version,
            data=validated.model_dump(mode="json"),
            created_by=operator.id,
        )
        db.session.add(record)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="requirements.add",
            target_kind="project_requirements",
            target_id=record.id,
            details={"project_id": project.id, "version": version},
        )
        db.session.commit()
        return record

    def add_evidence(
        self,
        operator_id: str,
        project_id: str,
        *,
        title: str,
        source_kind: str,
        source_locator: str,
        source_text: str,
        provenance_notes: str = "",
    ) -> Evidence:
        operator = require_operator(operator_id, "create_draft")
        if not db.session.get(Project, project_id):
            raise ValidationError("project not found")
        if not title.strip() or not source_text.strip() or not source_locator.strip():
            raise ValidationError("title, source locator, and source text are required")
        evidence = Evidence(
            project_id=project_id,
            title=title.strip(),
            source_kind=source_kind.strip() or "unresolved",
            source_locator=source_locator.strip(),
            source_text=source_text,
            provenance_notes=provenance_notes.strip(),
            content_hash=fingerprint(
                {
                    "source_kind": source_kind.strip() or "unresolved",
                    "source_locator": source_locator.strip(),
                    "source_text": source_text,
                }
            ),
            created_by=operator.id,
        )
        db.session.add(evidence)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="evidence.create",
            target_kind="evidence",
            target_id=evidence.id,
            details={"content_hash": evidence.content_hash},
        )
        db.session.commit()
        return evidence

    def add_claim(
        self,
        operator_id: str,
        project_id: str,
        *,
        statement: str,
        interpretation: str = "",
        uncertainty: str = "",
        evidence_ids: list[str] | None = None,
    ) -> Claim:
        operator = require_operator(operator_id, "create_draft")
        if not db.session.get(Project, project_id):
            raise ValidationError("project not found")
        if not statement.strip():
            raise ValidationError("claim statement is required")
        claim = Claim(
            project_id=project_id,
            statement=statement.strip(),
            interpretation=interpretation.strip(),
            uncertainty=uncertainty.strip(),
            created_by=operator.id,
        )
        linked_evidence: list[Evidence] = []
        for evidence_id in evidence_ids or []:
            evidence = db.session.get(Evidence, evidence_id)
            if evidence is None or evidence.project_id != project_id:
                raise ValidationError(f"evidence {evidence_id!r} is not in this project")
            linked_evidence.append(evidence)
        db.session.add(claim)
        db.session.flush()
        for evidence in linked_evidence:
            db.session.add(ClaimEvidence(claim=claim, evidence=evidence))
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="claim.create",
            target_kind="claim",
            target_id=claim.id,
            details={
                "evidence_ids": sorted(evidence_ids or []),
                "has_interpretation": bool(interpretation.strip()),
            },
        )
        db.session.commit()
        return claim

    def propose_correction(
        self,
        operator_id: str,
        *,
        target_kind: str,
        target_id: str,
        proposed_replacement: str,
        reason: str,
        evidence_reference: str = "",
    ) -> Correction:
        operator = require_operator(operator_id, "create_draft")
        target_models = {
            "claim": Claim,
            "evidence": Evidence,
            "project_requirements": ProjectRequirement,
        }
        if target_kind not in target_models:
            raise ValidationError("unsupported correction target kind")
        if db.session.get(target_models[target_kind], target_id) is None:
            raise ValidationError("correction target not found")
        if not proposed_replacement.strip() or not reason.strip():
            raise ValidationError("proposed replacement and reason are required")
        correction = Correction(
            target_kind=target_kind,
            target_id=target_id,
            proposed_replacement=proposed_replacement.strip(),
            reason=reason.strip(),
            evidence_reference=evidence_reference.strip(),
            created_by=operator.id,
        )
        db.session.add(correction)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="correction.propose",
            target_kind="correction",
            target_id=correction.id,
            details={"target_kind": target_kind, "target_id": target_id},
        )
        db.session.commit()
        return correction

    def review_correction(
        self, reviewer_id: str, correction_id: str, *, accept: bool
    ) -> Correction:
        reviewer = require_operator(reviewer_id, "review")
        correction = db.session.get(Correction, correction_id)
        if correction is None:
            raise ValidationError("correction not found")
        if correction.state != "proposed":
            raise ValidationError("only proposed corrections can be reviewed")
        if not accept:
            correction.state = "rejected"
        elif correction.target_kind == "claim":
            original = db.session.get(Claim, correction.target_id)
            if original is None:
                raise ValidationError("claim target not found")
            replacement = Claim(
                project_id=original.project_id,
                statement=correction.proposed_replacement,
                interpretation=original.interpretation,
                uncertainty=original.uncertainty,
                created_by=correction.created_by,
            )
            db.session.add(replacement)
            db.session.flush()
            for link in original.evidence_links:
                db.session.add(
                    ClaimEvidence(
                        claim=replacement,
                        evidence=link.evidence,
                        relevance=link.relevance,
                    )
                )
            original.superseded_by_id = replacement.id
            original.status = "superseded"
            correction.state = "accepted"
        else:
            correction.state = "accepted_pending_revision"
        correction.reviewed_by = reviewer.id
        correction.reviewed_at = datetime.now(UTC)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=reviewer.id,
            action="correction.review",
            target_kind="correction",
            target_id=correction.id,
            details={"state": correction.state},
        )
        db.session.commit()
        return correction

    def add_coordination(
        self,
        operator_id: str,
        project_id: str,
        *,
        section: str,
        title: str,
        body: str,
        references: list[Any] | None = None,
        unresolved: str = "",
    ) -> CoordinationRecord:
        operator = require_operator(operator_id, "create_draft")
        if not db.session.get(Project, project_id):
            raise ValidationError("project not found")
        section = section.upper()
        if section not in set("ABCDEF"):
            raise ValidationError("coordination section must be A through F")
        record = CoordinationRecord(
            project_id=project_id,
            section=section,
            title=title.strip(),
            body=body.strip(),
            references=TypeAdapter(list[object]).validate_python(references or []),
            unresolved=unresolved.strip(),
            created_by=operator.id,
        )
        if not record.title or not record.body:
            raise ValidationError("coordination title and body are required")
        db.session.add(record)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="coordination.add",
            target_kind="coordination",
            target_id=record.id,
            details={"section": section},
        )
        db.session.commit()
        return record

    def verify_evidence(
        self,
        reviewer_id: str,
        evidence_id: str,
        *,
        state: str,
        notes: str,
    ) -> Evidence:
        reviewer = require_operator(reviewer_id, "review")
        evidence = db.session.get(Evidence, evidence_id)
        if evidence is None:
            raise ValidationError("evidence not found")
        if state not in {"unverified", "verified", "disputed", "outdated"}:
            raise ValidationError("unsupported evidence verification state")
        if not notes.strip():
            raise ValidationError("verification notes are required")
        previous = evidence.verification_state
        evidence.verification_state = state
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=reviewer.id,
            action="evidence.verify",
            target_kind="evidence",
            target_id=evidence.id,
            details={
                "previous_state": previous,
                "new_state": state,
                "notes": notes.strip(),
            },
        )
        db.session.commit()
        return evidence

    def add_code_generation_record(
        self,
        operator_id: str,
        project_id: str,
        data: dict[str, Any],
    ) -> CodeGenerationRecord:
        operator = require_operator(operator_id, "create_draft")
        project = db.session.get(Project, project_id)
        if project is None:
            raise ValidationError("project not found")
        try:
            validated = CodeGenerationRequest.model_validate(data)
        except PydanticValidationError as exc:
            raise ValidationError(str(exc)) from exc
        version = (
            db.session.query(CodeGenerationRecord)
            .filter_by(project_id=project.id)
            .count()
            + 1
        )
        record = CodeGenerationRecord(
            project_id=project.id,
            version=version,
            data=validated.model_dump(mode="json"),
            approval_state=validated.approval_state,
            created_by=operator.id,
        )
        db.session.add(record)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="code_generation_record.add",
            target_kind="code_generation_record",
            target_id=record.id,
            details={"project_id": project.id, "version": version},
        )
        db.session.commit()
        return record

    def classify(
        self,
        operator_id: str,
        *,
        target_kind: str,
        target_id: str,
        tag_system: str,
        tag_value: str,
        description: str = "",
        source_reference: str = "",
    ) -> ClassificationRecord:
        operator = require_operator(operator_id, "create_draft")
        values = {
            "discussion_summary": {"A", "B", "C", "D", "E", "F"},
            "workforce_spec": {"A", "B", "C", "D", "E", "F"},
            "save_preference": {"A/A", "C/C", "D/D", "E/E", "F/F"},
            "information_structuring": {"a", "b", "c", "d"},
        }
        if tag_system not in values:
            raise ValidationError("unsupported tag system")
        if tag_value not in values[tag_system]:
            raise ValidationError(f"tag value is not valid for {tag_system}")
        record = ClassificationRecord(
            target_kind=target_kind.strip(),
            target_id=target_id.strip(),
            tag_system=tag_system,
            tag_value=tag_value,
            description=description.strip(),
            source_reference=source_reference.strip(),
            created_by=operator.id,
        )
        if not record.target_kind or not record.target_id:
            raise ValidationError("classification target is required")
        db.session.add(record)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="classification.add",
            target_kind="classification",
            target_id=record.id,
            details={"tag_system": tag_system, "tag_value": tag_value},
        )
        db.session.commit()
        return record

    def add_review(
        self,
        reviewer_id: str,
        project_id: str,
        *,
        target_kind: str,
        target_id: str,
        findings: str,
        checks: list[dict[str, Any]],
        recommendation: str,
    ) -> Review:
        reviewer = require_operator(reviewer_id, "review")
        if not db.session.get(Project, project_id):
            raise ValidationError("project not found")
        target_models = {
            "project": Project,
            "evidence": Evidence,
            "claim": Claim,
            "project_requirements": ProjectRequirement,
            "workflow": Workflow,
            "task_run": TaskRun,
            "step_run": StepRun,
            "evaluation": Evaluation,
            "source_index": SourceIndexModel,
            "hypothesis": HypothesisModel,
            "failure_record": FailureRecord,
        }
        if target_kind not in target_models:
            raise ValidationError("review target kind is not supported")
        target = db.session.get(target_models[target_kind], target_id)
        if target is None:
            raise ValidationError("review target not found")
        if target_kind == "project":
            target_project_id = target.id
        elif target_kind == "step_run":
            target_project_id = target.task_run.project_id
        else:
            target_project_id = target.project_id
        if target_project_id != project_id:
            raise ValidationError("review target belongs to a different project")
        review = Review(
            project_id=project_id,
            target_kind=target_kind.strip(),
            target_id=target_id.strip(),
            findings=findings.strip(),
            checks=checks,
            recommendation=recommendation.strip(),
            reviewer_id=reviewer.id,
        )
        if not review.target_kind or not review.target_id:
            raise ValidationError("review target is required")
        db.session.add(review)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=reviewer.id,
            action="review.add",
            target_kind="review",
            target_id=review.id,
            details={
                "reviewed_kind": review.target_kind,
                "reviewed_id": review.target_id,
            },
        )
        db.session.commit()
        return review

    def add_source_index(
        self,
        operator_id: str,
        project_id: str,
        data: dict[str, Any],
    ) -> SourceIndexModel:
        operator = require_operator(operator_id, "create_draft")
        if not db.session.get(Project, project_id):
            raise ValidationError("project not found")
        try:
            validated = SourceIndexRecord.model_validate(data)
        except PydanticValidationError as exc:
            raise ValidationError(str(exc)) from exc
        record = SourceIndexModel(
            project_id=project_id,
            data=validated.model_dump(mode="json"),
            created_by=operator.id,
        )
        db.session.add(record)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="source_index.add",
            target_kind="source_index",
            target_id=record.id,
            details={
                "provenance": validated.provenance,
                "access_status": validated.access_status,
            },
        )
        db.session.commit()
        return record

    def add_hypothesis(
        self,
        operator_id: str,
        project_id: str,
        data: dict[str, Any],
    ) -> HypothesisModel:
        operator = require_operator(operator_id, "create_draft")
        if not db.session.get(Project, project_id):
            raise ValidationError("project not found")
        try:
            validated = HypothesisRecord.model_validate(data)
        except PydanticValidationError as exc:
            raise ValidationError(str(exc)) from exc
        record = HypothesisModel(
            project_id=project_id,
            data=validated.model_dump(mode="json"),
            state=validated.state,
            created_by=operator.id,
        )
        db.session.add(record)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="hypothesis.add",
            target_kind="hypothesis",
            target_id=record.id,
            details={"state": record.state},
        )
        db.session.commit()
        return record

    def add_failure_record(
        self,
        operator_id: str,
        project_id: str,
        data: dict[str, Any],
    ) -> FailureRecord:
        operator = require_operator(operator_id, "create_draft")
        if not db.session.get(Project, project_id):
            raise ValidationError("project not found")
        try:
            validated = StructuredFailure.model_validate(data)
        except PydanticValidationError as exc:
            raise ValidationError(str(exc)) from exc
        record = FailureRecord(
            project_id=project_id,
            data=validated.model_dump(mode="json"),
            created_by=operator.id,
        )
        db.session.add(record)
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="failure_record.add",
            target_kind="failure_record",
            target_id=record.id,
            details={
                "error_type": validated.error_type,
                "recovery_action": validated.recovery_action,
            },
        )
        db.session.commit()
        return record
