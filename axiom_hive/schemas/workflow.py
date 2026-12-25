from typing import Literal

from pydantic import Field, model_validator

from .common import StrictRecord


class WorkflowStepDefinition(StrictRecord):
    action: str = Field(min_length=1)
    method: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    required_role: Literal["reviewer", "approver", "executor", "admin"] = "approver"
    adapter: str = Field(min_length=1)
    input_schema: dict = Field(default_factory=dict)
    allow_self_approval: bool = False


class WorkflowDefinition(StrictRecord):
    name: str = Field(min_length=1)
    purpose: str = Field(min_length=1)
    steps: list[WorkflowStepDefinition] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def require_bounded_steps(self):
        if len(self.steps) > 50:
            raise ValueError("workflow cannot contain more than 50 steps")
        return self
