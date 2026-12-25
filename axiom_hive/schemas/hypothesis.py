from typing import Literal

from pydantic import Field

from .common import SourceReference, StrictRecord


class VerificationCheck(StrictRecord):
    description: str = Field(min_length=1)
    outcome: Literal["pass", "fail", "not_run"]
    evidence_reference: str = ""


class HypothesisRecord(StrictRecord):
    schema_version: Literal["1.0"] = "1.0"
    statement: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    state: Literal["supported", "unresolved", "rejected"] = "unresolved"
    supporting_evidence: list[SourceReference] = Field(default_factory=list)
    non_confirming_evidence: list[SourceReference] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    verification_checks: list[VerificationCheck] = Field(default_factory=list)
    practical_risks: list[str] = Field(default_factory=list)
    unresolved_items: list[str] = Field(default_factory=list)
    human_review_disposition: Literal[
        "not_requested", "pending", "accepted", "rejected"
    ] = "not_requested"
    review_rationale: str = ""
