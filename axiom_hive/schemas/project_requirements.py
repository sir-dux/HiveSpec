from typing import Literal

from pydantic import Field

from .common import AuthorizationGate, SourceReference, StrictRecord


class ProjectRequirements(StrictRecord):
    schema_version: Literal["1.0"] = "1.0"
    project_name: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    supplied_requirements: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    role_needs: list[str] = Field(default_factory=list)
    terminology: dict[str, str] = Field(default_factory=dict)
    unresolved_items: list[str] = Field(default_factory=list)
    source_references: list[SourceReference] = Field(default_factory=list)
    authorization_gates: list[AuthorizationGate] = Field(default_factory=list)
    approval_state: Literal["not_requested", "pending", "approved", "rejected"] = (
        "not_requested"
    )
    human_approver: str | None = None
    approval_rationale: str = ""
