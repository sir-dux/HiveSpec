import pytest

from axiom_hive.domain.audit import record_event
from axiom_hive.domain.authorization import (
    require_independent_approval,
    require_operator,
)
from axiom_hive.domain.errors import AuthorizationError, ValidationError
from axiom_hive.domain.models import AuditEvent, Operator
from axiom_hive.extensions import db
from axiom_hive.services.operators import OperatorService


@pytest.fixture()
def initialized_db(app):
    db.create_all()
    return db


def test_role_capabilities_are_enforced(initialized_db):
    observer = Operator(name="Observer", roles=["observer"])
    contributor = Operator(name="Contributor", roles=["contributor"])
    initialized_db.session.add_all([observer, contributor])
    initialized_db.session.commit()

    assert require_operator(observer.id, "read") is observer
    with pytest.raises(AuthorizationError):
        require_operator(observer.id, "create_draft")
    assert require_operator(contributor.id, "create_draft") is contributor


def test_inactive_operator_cannot_act(initialized_db):
    operator = Operator(name="Inactive", roles=["admin"], active=False)
    initialized_db.session.add(operator)
    initialized_db.session.commit()

    with pytest.raises(AuthorizationError):
        require_operator(operator.id, "manage")


def test_independent_approval_rejects_requester(initialized_db):
    operator = Operator(name="Requester", roles=["approver"])
    initialized_db.session.add(operator)
    initialized_db.session.commit()

    with pytest.raises(AuthorizationError, match="independent"):
        require_independent_approval(
            operator.id,
            operator.id,
            allow_self_approval=False,
        )

    assert (
        require_independent_approval(
            operator.id,
            operator.id,
            allow_self_approval=True,
        )
        is operator
    )


def test_audit_event_distinguishes_human_and_software(initialized_db):
    human_event = record_event(
        actor_type="human",
        actor_id="operator-1",
        action="decision.approve",
        target_kind="step",
        target_id="step-1",
        correlation_id=" correlation ",
    )
    software_event = record_event(
        actor_type="software",
        actor_id=None,
        action="transition.complete",
        target_kind="step",
        target_id="step-1",
        details={"result": "valid"},
    )
    initialized_db.session.commit()

    assert human_event.correlation_id == "correlation"
    assert human_event.actor_type == "human"
    assert software_event.actor_type == "software"
    assert initialized_db.session.query(AuditEvent).count() == 2


def test_human_audit_event_requires_actor(initialized_db):
    with pytest.raises(ValidationError, match="actor identifier"):
        record_event(
            actor_type="human",
            actor_id=None,
            action="decision.approve",
            target_kind="step",
            target_id="step-1",
        )


def test_operator_password_change_requires_current_password(initialized_db):
    operator = OperatorService().create(
        name="Password owner",
        roles=["contributor", "admin"],
        password="original-password",
    )
    with pytest.raises(AuthorizationError, match="current password"):
        OperatorService().change_password(
            operator.id,
            operator.id,
            current_password="wrong-password",
            new_password="replacement-password",
        )
    OperatorService().change_password(
        operator.id,
        operator.id,
        current_password="original-password",
        new_password="replacement-password",
    )


def test_admin_cannot_deactivate_own_active_session(initialized_db):
    admin = OperatorService().create(
        name="Only administrator",
        roles=["admin"],
        password="administrator-password",
    )

    with pytest.raises(AuthorizationError, match="active session"):
        OperatorService().set_active(admin.id, admin.id, active=False)
