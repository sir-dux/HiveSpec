from collections.abc import Iterable

from ..extensions import db
from .errors import AuthorizationError
from .models import Operator

VALID_ROLES = frozenset(
    {"observer", "contributor", "reviewer", "approver", "executor", "admin"}
)

ROLE_CAPABILITIES = {
    "observer": {"read"},
    "contributor": {"read", "create_draft", "request_execution"},
    "reviewer": {"read", "review", "request_execution"},
    "approver": {"read", "approve"},
    "executor": {"read", "request_execution", "execute"},
    "admin": {
        "read",
        "create_draft",
        "review",
        "approve",
        "request_execution",
        "execute",
        "manage",
    },
}


def validate_roles(roles: Iterable[str]) -> list[str]:
    normalized = sorted(set(roles))
    invalid = sorted(set(normalized) - VALID_ROLES)
    if invalid:
        raise ValueError(f"unknown role(s): {', '.join(invalid)}")
    return normalized


def require_operator(operator_id: str, capability: str) -> Operator:
    operator = db.session.get(Operator, operator_id)
    if operator is None or not operator.active:
        raise AuthorizationError("active named operator required")
    capabilities: set[str] = set()
    for role in operator.roles:
        capabilities.update(ROLE_CAPABILITIES.get(role, set()))
    if capability not in capabilities:
        raise AuthorizationError(
            f"operator {operator.name!r} lacks capability {capability!r}"
        )
    return operator


def require_independent_approval(
    requester_id: str,
    approver_id: str,
    *,
    allow_self_approval: bool,
) -> Operator:
    approver = require_operator(approver_id, "approve")
    if requester_id == approver.id and not allow_self_approval:
        raise AuthorizationError(
            "independent approval is required for this step"
        )
    return approver
