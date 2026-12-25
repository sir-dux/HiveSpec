from dataclasses import dataclass

from werkzeug.security import check_password_hash, generate_password_hash

from ..domain.audit import record_event
from ..domain.authorization import require_operator, validate_roles
from ..domain.errors import AuthorizationError
from ..domain.models import Operator
from ..extensions import db


@dataclass(frozen=True, slots=True)
class OperatorSummary:
    id: str
    name: str
    roles: list[str]
    active: bool


class OperatorService:
    def create(
        self,
        *,
        name: str,
        roles: list[str],
        actor_id: str | None = None,
        password: str = "",
    ) -> Operator:
        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("operator name is required")
        if len(password) < 12:
            raise ValueError("operator password must contain at least 12 characters")
        if actor_id is None:
            if db.session.query(Operator).count() != 0:
                raise AuthorizationError(
                    "a managed profile change requires an existing admin operator"
                )
            actor_type = "software"
        else:
            require_operator(actor_id, "manage")
            actor_type = "human"
        normalized_roles = validate_roles(roles)
        if not normalized_roles:
            raise ValueError("at least one operator role is required")
        if actor_id is None and "admin" not in normalized_roles:
            raise ValueError("the bootstrap operator must include the admin role")
        operator = Operator(
            name=normalized_name,
            roles=normalized_roles,
            password_hash=generate_password_hash(password),
        )
        db.session.add(operator)
        db.session.flush()
        record_event(
            actor_type=actor_type,
            actor_id=actor_id,
            action="operator.create",
            target_kind="operator",
            target_id=operator.id,
            details={
                "name": operator.name,
                "roles": operator.roles,
                "setup_note": "password-authenticated local application profile",
            },
        )
        db.session.commit()
        return operator

    def change_password(
        self,
        actor_id: str,
        target_id: str,
        *,
        current_password: str = "",
        new_password: str,
    ) -> Operator:
        actor = require_operator(actor_id, "read")
        target = db.session.get(Operator, target_id)
        if target is None or not target.active:
            raise AuthorizationError("active target operator required")
        if len(new_password) < 12:
            raise ValueError("new password must contain at least 12 characters")
        if actor.id == target.id:
            if not target.password_hash or not check_password_hash(
                target.password_hash, current_password
            ):
                raise AuthorizationError("current password is invalid")
        elif actor.id != target.id and "admin" not in actor.roles:
            raise AuthorizationError("only an admin may reset another operator password")
        target.password_hash = generate_password_hash(new_password)
        target.session_version += 1
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=actor.id,
            action="operator.password_change",
            target_kind="operator",
            target_id=target.id,
            details={
                "changed_by_admin": actor.id != target.id,
            },
        )
        db.session.commit()
        return target

    def bootstrap_legacy_password(
        self,
        target_id: str,
        *,
        password: str,
    ) -> Operator:
        target = db.session.get(Operator, target_id)
        if target is None or not target.active:
            raise AuthorizationError("active target operator required")
        if target.password_hash:
            raise AuthorizationError(
                "legacy recovery is available only for operators without a password"
            )
        if len(password) < 12:
            raise ValueError("password must contain at least 12 characters")
        target.password_hash = generate_password_hash(password)
        target.session_version += 1
        db.session.flush()
        record_event(
            actor_type="software",
            actor_id=None,
            action="operator.legacy_password_bootstrap",
            target_kind="operator",
            target_id=target.id,
            details={
                "recovery_scope": "local command with explicit confirmation",
            },
        )
        db.session.commit()
        return target

    def set_active(
        self,
        actor_id: str,
        target_id: str,
        *,
        active: bool,
    ) -> Operator:
        actor = require_operator(actor_id, "manage")
        target = db.session.get(Operator, target_id)
        if target is None:
            raise AuthorizationError("target operator not found")
        if target.id == actor.id and not active:
            raise AuthorizationError("an operator cannot deactivate the active session")
        if not active and "admin" in target.roles:
            remaining_admins = (
                db.session.query(Operator)
                .filter(
                    Operator.id != target.id,
                    Operator.active.is_(True),
                )
                .all()
            )
            if not any("admin" in item.roles for item in remaining_admins):
                raise AuthorizationError(
                    "at least one active administrator must remain"
                )
        before = target.active
        target.active = active
        target.session_version += 1
        db.session.flush()
        record_event(
            actor_type="human",
            actor_id=actor.id,
            action="operator.active_change",
            target_kind="operator",
            target_id=target.id,
            details={"before": before, "after": active},
        )
        db.session.commit()
        return target

    def list_active(self) -> list[OperatorSummary]:
        operators = (
            db.session.query(Operator)
            .filter_by(active=True)
            .order_by(Operator.name)
            .all()
        )
        return [
            OperatorSummary(
                id=operator.id,
                name=operator.name,
                roles=list(operator.roles),
                active=operator.active,
            )
            for operator in operators
        ]
