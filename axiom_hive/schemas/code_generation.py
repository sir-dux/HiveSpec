from typing import Literal

from pydantic import Field

from .common import (
    AuthorizationGate,
    ImplementationStep,
    SourceReference,
    StrictRecord,
)


class CodeGenerationRequest(StrictRecord):
    schema_version: Literal["1.0"] = "1.0"
    objective: str = Field(min_length=1)
    target_repository: str = Field(min_length=1)
    target_paths: list[str] = Field(default_factory=list)
    supplied_requirements: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)
    steps: list[ImplementationStep] = Field(min_length=1)
    test_and_acceptance_criteria: list[str] = Field(default_factory=list)
    documentation_obligations: list[str] = Field(default_factory=list)
    source_references: list[SourceReference] = Field(default_factory=list)
    unresolved_items: list[str] = Field(default_factory=list)
    human_approver: str | None = None
    approval_state: Literal["not_requested", "pending", "approved", "rejected"] = (
        "not_requested"
    )
    authorization_gates: list[AuthorizationGate] = Field(default_factory=list)
    approval_rationale: str = ""
