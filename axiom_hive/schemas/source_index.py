from datetime import datetime
from typing import Literal

from pydantic import Field

from .common import StrictRecord


class SourceIndexRecord(StrictRecord):
    schema_version: Literal["1.0"] = "1.0"
    title: str = Field(min_length=1)
    locator: str = Field(min_length=1)
    provenance: Literal[
        "primary",
        "standards_body",
        "peer_reviewed",
        "internal_record",
        "secondary_commentary",
    ]
    currency: str = Field(min_length=1)
    methodology: Literal[
        "executed_test",
        "formal_specification",
        "observational_record",
        "assertion",
    ]
    relevance: str = Field(min_length=1)
    limitations: list[str] = Field(default_factory=list)
    support_fidelity: Literal[
        "explicit",
        "partial",
        "not_applicable",
        "contradicted",
    ]
    repository_visibility: Literal["public", "private", "trade_secret", "not_supplied"]
    access_status: Literal["available", "partial", "unavailable", "not_attempted"]
    recorded_at: datetime
