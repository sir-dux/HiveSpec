from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SourceReference(StrictRecord):
    category: str = Field(min_length=1)
    locator: str = Field(min_length=1)
    description: str = ""


class AuthorizationGate(StrictRecord):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "allOf": [
                {
                    "if": {
                        "properties": {
                            "state": {"enum": ["approved", "rejected"]}
                        }
                    },
                    "then": {
                        "required": [
                            "authorized_by",
                            "rationale",
                            "recorded_at",
                        ],
                        "properties": {
                            "authorized_by": {
                                "type": "string",
                                "minLength": 1,
                            },
                            "rationale": {
                                "type": "string",
                                "minLength": 1,
                            },
                            "recorded_at": {
                                "type": "string",
                                "format": "date-time",
                            },
                        },
                    },
                }
            ]
        },
    )

    gate: Literal[
        "research_authorization",
        "analysis_authorization",
        "development_authorization",
        "execution_authorization",
        "release_authorization",
    ]
    state: Literal["not_requested", "pending", "approved", "rejected"]
    authorized_by: str | None = None
    rationale: str = ""
    recorded_at: datetime | None = None

    @model_validator(mode="after")
    def require_human_record_for_decision(self):
        if self.state in {"approved", "rejected"} and (
            not self.authorized_by or not self.rationale.strip() or not self.recorded_at
        ):
            raise ValueError(
                "approved or rejected gates require an authorized human, "
                "rationale, and timestamp"
            )
        return self


class ImplementationStep(StrictRecord):
    action: str = Field(min_length=1)
    method: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    requires_approval: Literal[True] = True

    @field_validator("action", "method", "objective")
    @classmethod
    def reject_placeholders(cls, value: str) -> str:
        if value.lower() in {"todo", "tbd", "unknown"}:
            raise ValueError("step fields must not be placeholders")
        return value
