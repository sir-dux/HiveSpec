from dataclasses import dataclass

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
    ) -> Operator:
        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("operator name is required")
        if actor_id is None:
            if db.session.query(Operator).count() != 0:
                raise AuthorizationError(
                    "a managed profile change requires an existing admin operator"
                )
            actor_type = "software"
        else:
            require_operator(actor_id, "manage")
            actor_type = "human"
        operator = Operator(
            name=normalized_name,
            roles=validate_roles(roles),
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
                "setup_note": "local profile only; not authentication",
            },
        )
        db.session.commit()
        return operator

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
