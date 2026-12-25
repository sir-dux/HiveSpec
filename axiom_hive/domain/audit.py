from typing import Any

from ..extensions import db
from .errors import ValidationError
from .models import AuditEvent, new_id


def record_event(
    *,
    actor_type: str,
    actor_id: str | None,
    action: str,
    target_kind: str,
    target_id: str,
    details: dict[str, Any] | None = None,
    correlation_id: str | None = None,
) -> AuditEvent:
    if actor_type not in {"human", "software"}:
        raise ValidationError("actor type must be 'human' or 'software'")
    if actor_type == "human" and not actor_id:
        raise ValidationError("human audit events require an actor identifier")
    if not action.strip() or not target_kind.strip() or not target_id.strip():
        raise ValidationError(
            "audit action, target kind, and target identifier are required"
        )
    if details is not None and not isinstance(details, dict):
        raise ValidationError("audit details must be an object")
    event = AuditEvent(
        actor_type=actor_type,
        actor_id=actor_id,
        action=action.strip(),
        target_kind=target_kind.strip(),
        target_id=target_id.strip(),
        correlation_id=(correlation_id or new_id()).strip(),
        details=details or {},
    )
    db.session.add(event)
    return event
