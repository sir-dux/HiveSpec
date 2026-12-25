from datetime import UTC, datetime
from typing import Any

from pydantic import TypeAdapter
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.exc import IntegrityError

from ..domain.audit import record_event
from ..domain.authorization import require_operator
from ..domain.errors import AuthorizationError, ConflictError, ValidationError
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

    def update_project(
        self,
        operator_id: str,
        project_id: str,
        *,
        name: str | None = None,
        purpose: str | None = None,
        status: str | None = None,
    ) -> Project:
        operator = require_operator(operator_id, "create_draft")
        project = db.session.get(Project, project_id)
        if project is None:
            raise ValidationError("project not found")
        if project.owner_operator_id != operator.id and "admin" not in operator.roles:
            raise AuthorizationError("only the project owner or an admin may update it")
        if status is not None and status not in {"draft", "active", "archived"}:
            raise ValidationError("project status must be draft, active, or archived")
        before = {
            "name": project.name,
            "purpose": project.purpose,
            "status": project.status,
        }
        if name is not None:
            if not name.strip():
                raise ValidationError("project name cannot be empty")
            project.name = name.strip()
        if purpose is not None:
            project.purpose = purpose.strip()
        if status is not None:
            project.status = status
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="project.update",
            target_kind="project",
            target_id=project.id,
            details={
                "before": before,
                "after": {
                    "name": project.name,
                    "purpose": project.purpose,
                    "status": project.status,
                },
            },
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
        if validated.approval_state != "not_requested":
            raise ValidationError(
                "new requirements must start without an approval decision"
            )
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
        if target_kind != "claim":
            raise ValidationError(
                "the current correction workflow supports claim targets only"
            )
        target = db.session.get(Claim, target_id)
        if target is None:
            raise ValidationError("correction target not found")
        if target.status == "superseded":
            raise ValidationError("superseded claims cannot receive new corrections")
        existing = (
            db.session.query(Correction)
            .filter_by(
                target_kind="claim",
                target_id=target_id,
                state="proposed",
            )
            .one_or_none()
        )
        if existing is not None:
            raise ValidationError(
                "this claim already has a proposed correction awaiting review"
            )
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
        try:
            db.session.flush()
        except IntegrityError as exc:
            db.session.rollback()
            raise ConflictError(
                "another correction was proposed for this claim"
            ) from exc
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
        if correction.created_by == reviewer.id:
            raise AuthorizationError("correction review requires an independent reviewer")
        final_state = "accepted" if accept else "rejected"
        reviewed_at = datetime.now(UTC)
        claimed = (
            db.session.query(Correction)
            .filter(
                Correction.id == correction.id,
                Correction.state == "proposed",
            )
            .update(
                {
                    Correction.state: final_state,
                    Correction.reviewed_by: reviewer.id,
                    Correction.reviewed_at: reviewed_at,
                },
                synchronize_session="fetch",
            )
        )
        if claimed != 1:
            db.session.rollback()
            raise ConflictError("correction was reviewed during this request")
        if accept and correction.target_kind == "claim":
            original = db.session.get(Claim, correction.target_id)
            if original is None:
                raise ValidationError("claim target not found")
            if original.status == "superseded":
                raise ConflictError("claim was superseded during correction review")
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
            superseded = (
                db.session.query(Claim)
                .filter(
                    Claim.id == original.id,
                    Claim.status != "superseded",
                )
                .update(
                    {
                        Claim.superseded_by_id: replacement.id,
                        Claim.status: "superseded",
                    },
                    synchronize_session="fetch",
                )
            )
            if superseded != 1:
                db.session.rollback()
                raise ConflictError("claim was superseded during correction review")
        record_event(
            actor_type="human",
            actor_id=reviewer.id,
            action="correction.review",
            target_kind="correction",
            target_id=correction.id,
            details={"state": final_state},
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
        try:
            validated_references = TypeAdapter(list[object]).validate_python(
                references or []
            )
        except PydanticValidationError as exc:
            raise ValidationError("coordination references must be a JSON list") from exc
        record = CoordinationRecord(
            project_id=project_id,
            section=section,
            title=title.strip(),
            body=body.strip(),
            references=validated_references,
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
        if validated.approval_state != "not_requested":
            raise ValidationError(
                "new code-generation records must start without an approval decision"
            )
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
        project_id: str | None = None,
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
        target_models = {
            "project": Project,
            "evidence": Evidence,
            "claim": Claim,
            "workflow": Workflow,
            "task_run": TaskRun,
            "step_run": StepRun,
            "evaluation": Evaluation,
            "source_index": SourceIndexModel,
            "hypothesis": HypothesisModel,
            "failure_record": FailureRecord,
            "project_requirements": ProjectRequirement,
            "review": Review,
        }
        target_type = target_models.get(target_kind)
        if target_type is None:
            raise ValidationError("classification target kind is not supported")
        target = db.session.get(target_type, target_id)
        if target is None:
            raise ValidationError("classification target not found")
        if target_kind == "project":
            target_project_id = target.id
        elif target_kind == "step_run":
            target_project_id = target.task_run.project_id
        else:
            target_project_id = target.project_id
        if project_id is not None and target_project_id != project_id:
            raise ValidationError("classification target belongs to a different project")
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
        if not isinstance(checks, list) or not all(
            isinstance(check, dict) for check in checks
        ):
            raise ValidationError("review checks must be a JSON list of objects")
        if not findings.strip() or not recommendation.strip():
            raise ValidationError("review findings and recommendation are required")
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

    def close_review(
        self,
        reviewer_id: str,
        review_id: str,
        *,
        state: str,
        rationale: str,
    ) -> Review:
        reviewer = require_operator(reviewer_id, "review")
        review = db.session.get(Review, review_id)
        if review is None:
            raise ValidationError("review not found")
        if state not in {"resolved", "rejected"}:
            raise ValidationError("review state must be resolved or rejected")
        if review.state != "open":
            raise ConflictError("review is not open")
        if not rationale.strip():
            raise ValidationError("review closure rationale is required")
        if review.reviewer_id == reviewer.id:
            raise AuthorizationError("review closure requires an independent reviewer")
        recommendation = (
            f"{review.recommendation}\n\nClosure: {rationale.strip()}".strip()
        )
        closed = (
            db.session.query(Review)
            .filter(Review.id == review.id, Review.state == "open")
            .update(
                {
                    Review.state: state,
                    Review.recommendation: recommendation,
                },
                synchronize_session="fetch",
            )
        )
        if closed != 1:
            db.session.rollback()
            raise ConflictError("review changed during closure")
        record_event(
            actor_type="human",
            actor_id=reviewer.id,
            action="review.close",
            target_kind="review",
            target_id=review.id,
            details={"state": state, "rationale": rationale.strip()},
        )
        db.session.commit()
        return review

    def approve_record(
        self,
        approver_id: str,
        *,
        record_kind: str,
        record_id: str,
        decision: str,
        rationale: str,
    ) -> ProjectRequirement | CodeGenerationRecord:
        approver = require_operator(approver_id, "approve")
        model_map = {
            "project_requirements": ProjectRequirement,
            "code_generation_record": CodeGenerationRecord,
        }
        model = model_map.get(record_kind)
        if model is None:
            raise ValidationError("record kind is not approvable")
        record = db.session.get(model, record_id)
        if record is None:
            raise ValidationError("record not found")
        if decision not in {"approved", "rejected"}:
            raise ValidationError("decision must be approved or rejected")
        if not rationale.strip():
            raise ValidationError("approval rationale is required")
        if record.created_by == approver.id:
            raise AuthorizationError("record approval requires an independent approver")
        previous = (
            record.status
            if isinstance(record, ProjectRequirement)
            else record.approval_state
        )
        current = previous
        updated_data = dict(record.data)
        if isinstance(record, ProjectRequirement):
            if record.status != "draft":
                raise ConflictError("only draft requirements can be approved")
            updated_data["approval_state"] = decision
            updated_data["human_approver"] = approver.name
            updated = (
                db.session.query(ProjectRequirement)
                .filter(
                    ProjectRequirement.id == record.id,
                    ProjectRequirement.status == "draft",
                )
                .update(
                    {
                        ProjectRequirement.status: decision,
                        ProjectRequirement.data: updated_data
                        | {"approval_rationale": rationale.strip()},
                    },
                    synchronize_session="fetch",
                )
            )
        else:
            if record.approval_state not in {"not_requested", "pending"}:
                raise ConflictError("code-generation record has already been decided")
            updated_data["approval_state"] = decision
            updated_data["human_approver"] = approver.name
            updated = (
                db.session.query(CodeGenerationRecord)
                .filter(
                    CodeGenerationRecord.id == record.id,
                    CodeGenerationRecord.approval_state.in_(
                        {"not_requested", "pending"}
                    ),
                )
                .update(
                    {
                        CodeGenerationRecord.approval_state: decision,
                        CodeGenerationRecord.data: updated_data
                        | {"approval_rationale": rationale.strip()},
                    },
                    synchronize_session="fetch",
                )
            )
        if updated != 1:
            db.session.rollback()
            raise ConflictError("record approval changed during the request")
        record_event(
            actor_type="human",
            actor_id=approver.id,
            action=f"{record_kind}.{decision}",
            target_kind=record_kind,
            target_id=record.id,
            details={
                "previous_state": current,
                "rationale": rationale.strip(),
            },
        )
        db.session.commit()
        return record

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
        if validated.state != "unresolved":
            raise ValidationError("new hypotheses must begin as unresolved")
        if validated.human_review_disposition not in {
            "not_requested",
            "pending",
        }:
            raise ValidationError(
                "new hypothesis review decisions require a separate review"
            )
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

    def review_hypothesis(
        self,
        reviewer_id: str,
        hypothesis_id: str,
        *,
        disposition: str,
        rationale: str,
    ) -> HypothesisModel:
        reviewer = require_operator(reviewer_id, "review")
        hypothesis = db.session.get(HypothesisModel, hypothesis_id)
        if hypothesis is None:
            raise ValidationError("hypothesis not found")
        if hypothesis.created_by == reviewer.id:
            raise AuthorizationError(
                "hypothesis review requires an independent reviewer"
            )
        if disposition not in {"accepted", "rejected"}:
            raise ValidationError("hypothesis disposition must be accepted or rejected")
        if hypothesis.data["human_review_disposition"] != "pending" and (
            hypothesis.data["human_review_disposition"] != "not_requested"
        ):
            raise ConflictError("hypothesis has already been reviewed")
        if not rationale.strip():
            raise ValidationError("hypothesis review rationale is required")
        updated_data = dict(hypothesis.data)
        updated_data["human_review_disposition"] = disposition
        updated_data["state"] = "supported" if disposition == "accepted" else "rejected"
        updated_data["review_rationale"] = rationale.strip()
        updated = (
            db.session.query(HypothesisModel)
            .filter(
                HypothesisModel.id == hypothesis.id,
                HypothesisModel.state == "unresolved",
            )
            .update(
                {
                    HypothesisModel.data: updated_data,
                    HypothesisModel.state: updated_data["state"],
                },
                synchronize_session="fetch",
            )
        )
        if updated != 1:
            db.session.rollback()
            raise ConflictError("hypothesis changed during review")
        record_event(
            actor_type="human",
            actor_id=reviewer.id,
            action="hypothesis.review",
            target_kind="hypothesis",
            target_id=hypothesis.id,
            details={
                "disposition": disposition,
                "rationale": rationale.strip(),
            },
        )
        db.session.commit()
        return hypothesis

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
