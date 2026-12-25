import json
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import wraps

from alembic.script import ScriptDirectory
from alembic.util.exc import CommandError
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug import Response
from werkzeug.security import check_password_hash

from ..domain.audit import record_event
from ..domain.errors import AuthorizationError, ConflictError, ValidationError, WorkflowError
from ..domain.models import (
    Approval,
    AuditEvent,
    Claim,
    ClassificationRecord,
    CodeGenerationRecord,
    CoordinationRecord,
    Correction,
    Evaluation,
    Evidence,
    FailureRecord,
    Hypothesis,
    Operator,
    Project,
    Review,
    SourceIndex,
    StepRun,
    TaskRun,
    Workflow,
)
from ..extensions import db
from ..migrations import _config
from ..services.evaluations import EvaluationService
from ..services.operators import OperatorService
from ..services.records import RecordService
from ..services.workflows import WorkflowService

web = Blueprint("web", __name__)
record_service = RecordService()
workflow_service = WorkflowService()
evaluation_service = EvaluationService()


def _operator() -> Operator | None:
    operator_id = session.get("operator_id")
    if not operator_id:
        return None
    operator = db.session.get(Operator, operator_id)
    if operator and session.get("_authenticated_operator_id") != operator.id:
        return None
    if operator and session.get("_session_version") != operator.session_version:
        return None
    return operator if operator and operator.active else None


def _csrf_token() -> str:
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def operator_required(function: Callable[..., str | Response]):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if _operator() is None:
            flash("Select a local operator profile to continue.")
            return redirect(url_for("web.index"))
        return function(*args, **kwargs)

    return wrapper


@web.before_app_request
def check_csrf() -> None:
    authenticated_at = session.get("authenticated_at")
    if authenticated_at:
        try:
            signed_in_at = datetime.fromisoformat(authenticated_at)
        except ValueError:
            session.clear()
            return
        if datetime.now(UTC) - signed_in_at > timedelta(hours=8):
            session.clear()
            if request.endpoint not in {"web.index", "web.login", "web.setup"}:
                abort(401, description="The authenticated session has expired.")
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return
    supplied = request.form.get("_csrf_token", "")
    expected = session.get("_csrf_token", "")
    if not supplied or not expected or not secrets.compare_digest(supplied, expected):
        abort(400, description="The form token is missing or invalid.")


@web.app_context_processor
def global_context() -> dict:
    return {
        "csrf_token": _csrf_token(),
        "current_operator": _operator(),
        "operators": Operator.query.filter_by(active=True).order_by(Operator.name).all(),
    }


@web.app_errorhandler(400)
def bad_request(error) -> tuple[str, int]:
    return render_template("error.html", title="Invalid request", message=error.description), 400


@web.app_errorhandler(403)
def forbidden(error) -> tuple[str, int]:
    return render_template("error.html", title="Not authorized", message=error.description), 403


@web.app_errorhandler(IntegrityError)
def record_conflict(error) -> tuple[str, int]:
    db.session.rollback()
    return (
        render_template(
            "error.html",
            title="Conflicting update",
            message="Another request changed the same record. Review the current state and retry.",
        ),
        409,
    )


def _json_field(name: str, default):
    raw = request.form.get(name, "").strip()
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"{name} must contain valid JSON: {exc.msg}") from exc


def _redirect_with_error(message: str, endpoint: str, **values) -> Response:
    flash(message)
    return redirect(url_for(endpoint, **values))


@web.get("/")
def index() -> str | Response:
    operator_count = Operator.query.count()
    if operator_count == 0:
        return redirect(url_for("web.setup"))
    if _operator() is None:
        return render_template(
            "login.html",
            operators=Operator.query.filter_by(active=True).order_by(Operator.name).all(),
        )
    return render_template(
        "index.html",
        project_count=Project.query.count(),
        evidence_count=Evidence.query.count(),
        claim_count=Claim.query.count(),
        pending_steps=StepRun.query.filter_by(state="awaiting_approval").all(),
        recent_events=AuditEvent.query.order_by(AuditEvent.created_at.desc()).limit(12).all(),
    )


@web.get("/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
        revision = db.session.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one_or_none()
        expected = ScriptDirectory.from_config(_config()).get_current_head()
    except (SQLAlchemyError, CommandError, OSError):
        return {"status": "not_ready", "database": "error"}, 503
    if revision != expected:
        return {
            "status": "not_ready",
            "database_revision": revision or "",
            "expected_revision": expected or "",
        }, 503
    return {"status": "ok", "database_revision": revision}


@web.route("/setup", methods=["GET", "POST"])
def setup() -> str | Response:
    if Operator.query.count():
        return redirect(url_for("web.index"))
    if request.method == "POST":
        try:
            operator = OperatorService().create(
                name=request.form.get("name", ""),
                roles=["admin"],
                password=request.form.get("password", ""),
            )
            session["operator_id"] = operator.id
            session["_authenticated_operator_id"] = operator.id
            session["_session_version"] = operator.session_version
            session["authenticated_at"] = datetime.now(UTC).isoformat()
            flash("Administrator profile created and signed in.")
            return redirect(url_for("web.index"))
        except (ValidationError, ValueError) as exc:
            flash(str(exc))
    return render_template("setup.html")


@web.post("/login")
def login() -> Response:
    operator = db.session.get(Operator, request.form.get("operator_id", ""))
    password = request.form.get("password", "")
    if (
        operator is None
        or not operator.active
        or not operator.password_hash
        or not check_password_hash(operator.password_hash, password)
    ):
        flash("Operator name or password is invalid.")
        return redirect(url_for("web.index"))
    session.clear()
    session["operator_id"] = operator.id
    session["_authenticated_operator_id"] = operator.id
    session["_session_version"] = operator.session_version
    session["authenticated_at"] = datetime.now(UTC).isoformat()
    _csrf_token()
    record_event(
        actor_type="human",
        actor_id=operator.id,
        action="operator.sign_in",
        target_kind="operator",
        target_id=operator.id,
    )
    db.session.commit()
    flash(f"Signed in as {operator.name}.")
    return redirect(url_for("web.index"))


@web.post("/operators/clear")
@operator_required
def clear_operator() -> Response:
    operator = _operator()
    if operator is not None:
        record_event(
            actor_type="human",
            actor_id=operator.id,
            action="operator.sign_out",
            target_kind="operator",
            target_id=operator.id,
        )
        db.session.commit()
    session.clear()
    return redirect(url_for("web.index"))


@web.post("/account/password")
@operator_required
def change_password() -> Response:
    operator = _operator()
    assert operator is not None
    try:
        OperatorService().change_password(
            operator.id,
            operator.id,
            current_password=request.form.get("current_password", ""),
            new_password=request.form.get("new_password", ""),
        )
    except (AuthorizationError, ValueError) as exc:
        flash(str(exc))
        return redirect(url_for("web.index"))
    session.clear()
    flash("Password changed. Sign in with the new password.")
    return redirect(url_for("web.index"))


@web.get("/admin/operators")
@operator_required
def operator_admin() -> str | Response:
    operator = _operator()
    assert operator is not None
    if "admin" not in operator.roles:
        flash("Administrator authority is required.")
        return redirect(url_for("web.index"))
    return render_template(
        "operators.html",
        managed_operators=Operator.query.order_by(Operator.name).all(),
    )


@web.post("/admin/operators")
@operator_required
def create_managed_operator() -> Response:
    operator = _operator()
    assert operator is not None
    try:
        OperatorService().create(
            name=request.form.get("name", ""),
            roles=request.form.getlist("roles"),
            actor_id=operator.id,
            password=request.form.get("password", ""),
        )
    except (AuthorizationError, ValueError) as exc:
        flash(str(exc))
    return redirect(url_for("web.operator_admin"))


@web.post("/admin/operators/<target_id>/password")
@operator_required
def reset_managed_password(target_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        OperatorService().change_password(
            operator.id,
            target_id,
            new_password=request.form.get("new_password", ""),
        )
        flash("Operator password was reset.")
    except (AuthorizationError, ValueError) as exc:
        flash(str(exc))
    return redirect(url_for("web.operator_admin"))


@web.post("/admin/operators/<target_id>/active")
@operator_required
def set_operator_active(target_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        OperatorService().set_active(
            operator.id,
            target_id,
            active=request.form.get("active") == "true",
        )
    except AuthorizationError as exc:
        flash(str(exc))
    return redirect(url_for("web.operator_admin"))


@web.get("/projects")
@operator_required
def projects() -> str:
    return render_template(
        "projects.html",
        projects=Project.query.order_by(Project.created_at.desc()).all(),
    )


@web.post("/projects")
@operator_required
def create_project() -> Response:
    operator = _operator()
    assert operator is not None
    try:
        project = record_service.create_project(
            operator.id,
            name=request.form.get("name", ""),
            purpose=request.form.get("purpose", ""),
        )
    except (AuthorizationError, ValidationError, ConflictError) as exc:
        return _redirect_with_error(str(exc), "web.projects")
    return redirect(url_for("web.project_detail", project_id=project.id))


@web.post("/projects/<project_id>/update")
@operator_required
def update_project(project_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        record_service.update_project(
            operator.id,
            project_id,
            name=request.form.get("name"),
            purpose=request.form.get("purpose"),
            status=request.form.get("status"),
        )
    except (AuthorizationError, ValidationError, ConflictError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.project_detail", project_id=project_id))


@web.get("/projects/<project_id>")
@operator_required
def project_detail(project_id: str) -> str:
    project = db.session.get(Project, project_id)
    if project is None:
        abort(404)
    project_claims = (
        Claim.query.filter_by(project_id=project.id)
        .order_by(Claim.created_at.desc())
        .all()
    )
    claim_ids = [claim.id for claim in project_claims]
    corrections = (
        Correction.query.filter(
            Correction.target_kind == "claim",
            Correction.target_id.in_(claim_ids or [""]),
        ).order_by(Correction.created_at.desc()).all()
    )
    return render_template(
        "project_detail.html",
        project=project,
        requirements=list(reversed(project.requirements)),
        evidence=Evidence.query.filter_by(project_id=project.id)
        .order_by(Evidence.created_at.desc())
        .all(),
        claims=project_claims,
        corrections=corrections,
        classifications=ClassificationRecord.query.filter_by(
            target_kind="project",
            target_id=project.id,
        ).all(),
        workflows=Workflow.query.filter_by(project_id=project.id)
        .order_by(Workflow.created_at.desc())
        .all(),
        task_runs=TaskRun.query.filter_by(project_id=project.id)
        .order_by(TaskRun.created_at.desc())
        .all(),
        code_generation_records=CodeGenerationRecord.query.filter_by(
            project_id=project.id
        ).order_by(CodeGenerationRecord.created_at.desc()).all(),
        coordination_records=CoordinationRecord.query.filter_by(
            project_id=project.id
        ).order_by(CoordinationRecord.created_at.desc()).all(),
        reviews=Review.query.filter_by(project_id=project.id)
        .order_by(Review.created_at.desc())
        .all(),
        source_records=SourceIndex.query.filter_by(project_id=project.id)
        .order_by(SourceIndex.created_at.desc())
        .all(),
        hypotheses=Hypothesis.query.filter_by(project_id=project.id)
        .order_by(Hypothesis.created_at.desc())
        .all(),
        failure_records=FailureRecord.query.filter_by(project_id=project.id)
        .order_by(FailureRecord.created_at.desc())
        .all(),
        evaluations=Evaluation.query.filter_by(project_id=project.id)
        .order_by(Evaluation.created_at.desc())
        .all(),
        evaluations_enabled=current_app.config["EVALUATIONS_ENABLED"],
    )


@web.post("/projects/<project_id>/requirements")
@operator_required
def add_requirements(project_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        record_service.add_requirements(
            operator.id,
            project_id,
            _json_field("requirements", {}),
        )
    except (AuthorizationError, ValidationError, ConflictError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.project_detail", project_id=project_id))


@web.post("/projects/<project_id>/evidence")
@operator_required
def add_evidence(project_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        record_service.add_evidence(
            operator.id,
            project_id,
            title=request.form.get("title", ""),
            source_kind=request.form.get("source_kind", ""),
            source_locator=request.form.get("source_locator", ""),
            source_text=request.form.get("source_text", ""),
            provenance_notes=request.form.get("provenance_notes", ""),
        )
    except (AuthorizationError, ValidationError, ConflictError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.project_detail", project_id=project_id))


@web.post("/projects/<project_id>/claims")
@operator_required
def add_claim(project_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        record_service.add_claim(
            operator.id,
            project_id,
            statement=request.form.get("statement", ""),
            interpretation=request.form.get("interpretation", ""),
            uncertainty=request.form.get("uncertainty", ""),
            evidence_ids=request.form.getlist("evidence_ids"),
        )
    except (AuthorizationError, ValidationError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.project_detail", project_id=project_id))


@web.post("/projects/<project_id>/code-generation")
@operator_required
def add_code_generation(project_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        record_service.add_code_generation_record(
            operator.id,
            project_id,
            _json_field("record", {}),
        )
    except (AuthorizationError, ValidationError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.project_detail", project_id=project_id))


@web.post("/projects/<project_id>/coordination")
@operator_required
def add_coordination(project_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        record_service.add_coordination(
            operator.id,
            project_id,
            section=request.form.get("section", ""),
            title=request.form.get("title", ""),
            body=request.form.get("body", ""),
            references=_json_field("references", []),
            unresolved=request.form.get("unresolved", ""),
        )
    except (AuthorizationError, ValidationError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.project_detail", project_id=project_id))


@web.post("/projects/<project_id>/classification")
@operator_required
def add_classification(project_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        record_service.classify(
            operator.id,
            target_kind=request.form.get("target_kind", ""),
            target_id=request.form.get("target_id", ""),
            tag_system=request.form.get("tag_system", ""),
            tag_value=request.form.get("tag_value", ""),
            description=request.form.get("description", ""),
            source_reference=request.form.get("source_reference", ""),
            project_id=project_id,
        )
    except (AuthorizationError, ValidationError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.project_detail", project_id=project_id))


@web.post("/projects/<project_id>/reviews")
@operator_required
def add_review(project_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        record_service.add_review(
            operator.id,
            project_id,
            target_kind=request.form.get("target_kind", ""),
            target_id=request.form.get("target_id", ""),
            findings=request.form.get("findings", ""),
            checks=_json_field("checks", []),
            recommendation=request.form.get("recommendation", ""),
        )
    except (AuthorizationError, ValidationError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.project_detail", project_id=project_id))


@web.post("/reviews/<review_id>/close")
@operator_required
def close_review(review_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    review = db.session.get(Review, review_id)
    if review is None:
        abort(404)
    try:
        record_service.close_review(
            operator.id,
            review.id,
            state=request.form.get("state", ""),
            rationale=request.form.get("rationale", ""),
        )
    except (AuthorizationError, ValidationError, ConflictError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=review.project_id
        )
    return redirect(url_for("web.project_detail", project_id=review.project_id))


@web.post("/records/<record_kind>/<record_id>/approve")
@operator_required
def approve_record(record_kind: str, record_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        record = record_service.approve_record(
            operator.id,
            record_kind=record_kind,
            record_id=record_id,
            decision=request.form.get("decision", ""),
            rationale=request.form.get("rationale", ""),
        )
    except (AuthorizationError, ValidationError, ConflictError) as exc:
        project_id = request.form.get("project_id", "")
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.project_detail", project_id=record.project_id))


@web.post("/projects/<project_id>/source-index")
@operator_required
def add_source_index(project_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        record_service.add_source_index(
            operator.id,
            project_id,
            _json_field("record", {}),
        )
    except (AuthorizationError, ValidationError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.project_detail", project_id=project_id))


@web.post("/projects/<project_id>/hypotheses")
@operator_required
def add_hypothesis(project_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        record_service.add_hypothesis(
            operator.id,
            project_id,
            _json_field("record", {}),
        )
    except (AuthorizationError, ValidationError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.project_detail", project_id=project_id))


@web.post("/hypotheses/<hypothesis_id>/review")
@operator_required
def review_hypothesis(hypothesis_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    hypothesis = db.session.get(Hypothesis, hypothesis_id)
    if hypothesis is None:
        abort(404)
    try:
        record_service.review_hypothesis(
            operator.id,
            hypothesis.id,
            disposition=request.form.get("disposition", ""),
            rationale=request.form.get("rationale", ""),
        )
    except (AuthorizationError, ValidationError, ConflictError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=hypothesis.project_id
        )
    return redirect(
        url_for("web.project_detail", project_id=hypothesis.project_id)
    )


@web.post("/projects/<project_id>/failures")
@operator_required
def add_failure(project_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        record_service.add_failure_record(
            operator.id,
            project_id,
            _json_field("record", {}),
        )
    except (AuthorizationError, ValidationError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.project_detail", project_id=project_id))


@web.post("/projects/<project_id>/evaluations")
@operator_required
def add_evaluation(project_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        evaluation_service.run_fixture(
            operator.id,
            project_id,
            _json_field("record", {}),
        )
    except (AuthorizationError, ValidationError, WorkflowError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.project_detail", project_id=project_id))


@web.post("/evaluations/<evaluation_id>/review")
@operator_required
def review_evaluation(evaluation_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    evaluation = db.session.get(Evaluation, evaluation_id)
    if evaluation is None:
        abort(404)
    try:
        evaluation_service.review(
            operator.id,
            evaluation_id,
            state=request.form.get("state", ""),
            notes=request.form.get("notes", ""),
        )
    except (AuthorizationError, ValidationError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=evaluation.project_id
        )
    return redirect(
        url_for("web.project_detail", project_id=evaluation.project_id)
    )


@web.post("/claims/<claim_id>/corrections")
@operator_required
def propose_claim_correction(claim_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    claim = db.session.get(Claim, claim_id)
    if claim is None:
        abort(404)
    try:
        record_service.propose_correction(
            operator.id,
            target_kind="claim",
            target_id=claim.id,
            proposed_replacement=request.form.get("proposed_replacement", ""),
            reason=request.form.get("reason", ""),
            evidence_reference=request.form.get("evidence_reference", ""),
        )
    except (AuthorizationError, ValidationError, ConflictError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=claim.project_id
        )
    return redirect(url_for("web.project_detail", project_id=claim.project_id))


@web.post("/corrections/<correction_id>/review")
@operator_required
def review_correction(correction_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    correction = db.session.get(Correction, correction_id)
    if correction is None:
        abort(404)
    target = db.session.get(Claim, correction.target_id)
    if target is None:
        abort(404)
    try:
        record_service.review_correction(
            operator.id,
            correction.id,
            accept=request.form.get("decision") == "accept",
        )
    except (AuthorizationError, ValidationError, ConflictError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=target.project_id
        )
    return redirect(url_for("web.project_detail", project_id=target.project_id))


@web.post("/evidence/<evidence_id>/verify")
@operator_required
def verify_evidence(evidence_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    evidence = db.session.get(Evidence, evidence_id)
    if evidence is None:
        abort(404)
    try:
        record_service.verify_evidence(
            operator.id,
            evidence_id,
            state=request.form.get("state", ""),
            notes=request.form.get("notes", ""),
        )
    except (AuthorizationError, ValidationError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=evidence.project_id
        )
    return redirect(url_for("web.project_detail", project_id=evidence.project_id))


@web.post("/projects/<project_id>/workflows")
@operator_required
def create_workflow(project_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        workflow = workflow_service.create_workflow(
            operator.id,
            project_id,
            _json_field("workflow", {}),
        )
    except (AuthorizationError, ValidationError) as exc:
        return _redirect_with_error(
            str(exc), "web.project_detail", project_id=project_id
        )
    return redirect(url_for("web.workflow_detail", workflow_id=workflow.id))


@web.get("/workflows/<workflow_id>")
@operator_required
def workflow_detail(workflow_id: str) -> str:
    workflow = db.session.get(Workflow, workflow_id)
    if workflow is None:
        abort(404)
    definition = {
        "name": workflow.name,
        "purpose": workflow.purpose,
        "steps": [
            {
                "action": step.action,
                "method": step.method,
                "objective": step.objective,
                "required_role": step.required_role,
                "adapter": step.adapter,
                "input_schema": step.input_schema,
                "allow_self_approval": step.allow_self_approval,
            }
            for step in workflow.steps
        ],
    }
    return render_template(
        "workflow_detail.html",
        workflow=workflow,
        workflow_definition=definition,
    )


@web.post("/workflows/<workflow_id>/edit")
@operator_required
def edit_workflow(workflow_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        workflow_service.update_draft(
            operator.id,
            workflow_id,
            _json_field("workflow", {}),
            expected_draft_revision=request.form.get(
                "expected_draft_revision", -1, type=int
            ),
        )
    except (AuthorizationError, ValidationError, ConflictError) as exc:
        return _redirect_with_error(
            str(exc), "web.workflow_detail", workflow_id=workflow_id
        )
    return redirect(url_for("web.workflow_detail", workflow_id=workflow_id))


@web.post("/workflows/<workflow_id>/revisions")
@operator_required
def create_workflow_revision(workflow_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        revision = workflow_service.create_revision(operator.id, workflow_id)
    except (AuthorizationError, ValidationError, ConflictError) as exc:
        return _redirect_with_error(
            str(exc), "web.workflow_detail", workflow_id=workflow_id
        )
    return redirect(url_for("web.workflow_detail", workflow_id=revision.id))


@web.post("/workflows/<workflow_id>/publish")
@operator_required
def publish_workflow(workflow_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        workflow_service.publish(
            operator.id,
            workflow_id,
            expected_draft_revision=request.form.get(
                "expected_draft_revision", -1, type=int
            ),
            rationale=request.form.get("rationale", ""),
        )
    except (AuthorizationError, ValidationError, ConflictError) as exc:
        return _redirect_with_error(
            str(exc), "web.workflow_detail", workflow_id=workflow_id
        )
    return redirect(url_for("web.workflow_detail", workflow_id=workflow_id))


@web.post("/workflows/<workflow_id>/runs")
@operator_required
def start_run(workflow_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    try:
        task_run = workflow_service.start_run(
            operator.id,
            workflow_id,
            step_inputs=_json_field("step_inputs", {}),
        )
    except (AuthorizationError, ValidationError, WorkflowError) as exc:
        return _redirect_with_error(
            str(exc), "web.workflow_detail", workflow_id=workflow_id
        )
    return redirect(url_for("web.task_run_detail", task_run_id=task_run.id))


@web.get("/task-runs/<task_run_id>")
@operator_required
def task_run_detail(task_run_id: str) -> str:
    task_run = db.session.get(TaskRun, task_run_id)
    if task_run is None:
        abort(404)
    approvals = (
        Approval.query.filter(
            Approval.step_run_id.in_(
                [step.id for step in task_run.step_runs] or [""]
            )
        )
        .order_by(Approval.created_at)
        .all()
    )
    return render_template(
        "task_run_detail.html",
        task_run=task_run,
        approvals=approvals,
    )


@web.post("/step-runs/<step_run_id>/approve")
@operator_required
def approve_step(step_run_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    step = db.session.get(StepRun, step_run_id)
    if step is None:
        abort(404)
    try:
        workflow_service.approve_step(
            operator.id,
            step.id,
            rationale=request.form.get("rationale", ""),
            decision=request.form.get("decision", "approved"),
        )
    except (
        AuthorizationError,
        ValidationError,
        ConflictError,
        WorkflowError,
    ) as exc:
        return _redirect_with_error(
            str(exc), "web.task_run_detail", task_run_id=step.task_run_id
        )
    return redirect(url_for("web.task_run_detail", task_run_id=step.task_run_id))


@web.post("/step-runs/<step_run_id>/execute")
@operator_required
def execute_step(step_run_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    step = db.session.get(StepRun, step_run_id)
    if step is None:
        abort(404)
    try:
        workflow_service.execute_step(operator.id, step.id)
    except (
        AuthorizationError,
        ValidationError,
        ConflictError,
        WorkflowError,
    ) as exc:
        return _redirect_with_error(
            str(exc), "web.task_run_detail", task_run_id=step.task_run_id
        )
    return redirect(url_for("web.task_run_detail", task_run_id=step.task_run_id))


@web.post("/step-runs/<step_run_id>/retry")
@operator_required
def retry_step(step_run_id: str) -> Response:
    operator = _operator()
    assert operator is not None
    step = db.session.get(StepRun, step_run_id)
    if step is None:
        abort(404)
    try:
        retry = workflow_service.retry_step(operator.id, step.id)
    except (AuthorizationError, ValidationError, ConflictError) as exc:
        return _redirect_with_error(
            str(exc), "web.task_run_detail", task_run_id=step.task_run_id
        )
    return redirect(url_for("web.task_run_detail", task_run_id=retry.task_run_id))


@web.get("/audit")
@operator_required
def audit() -> str:
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = 100
    query = AuditEvent.query.order_by(AuditEvent.created_at.desc())
    total = query.count()
    return render_template(
        "audit.html",
        events=query.offset((page - 1) * per_page).limit(per_page).all(),
        page=page,
        total_pages=max(1, (total + per_page - 1) // per_page),
        total=total,
    )
