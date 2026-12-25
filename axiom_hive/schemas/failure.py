from typing import Literal

from pydantic import Field

from .common import StrictRecord


class StructuredFailure(StrictRecord):
    schema_version: Literal["1.0"] = "1.0"
    error_type: Literal[
        "validation",
        "source_access",
        "contradiction",
        "permission",
        "execution",
    ]
    location: str = Field(min_length=1)
    cause: str = Field(min_length=1)
    impact: str = Field(min_length=1)
    recovery_action: Literal["STOP", "EXPLAIN", "RESET", "HUMAN_REVIEW"]
    claim_dependencies_blocked: list[str] = Field(default_factory=list)
