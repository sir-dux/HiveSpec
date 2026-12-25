from typing import Literal

from pydantic import Field

from .common import StrictRecord


class EvaluationRequest(StrictRecord):
    schema_version: Literal["1.0"] = "1.0"
    model_identifier: str = Field(min_length=1)
    prompt_reference: str = Field(min_length=1)
    input_data: dict = Field(default_factory=dict)
    rubric: dict = Field(default_factory=dict)
    provider: str = "fixture"
