import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError as PydanticValidationError

from axiom_hive.schemas import (
    CodeGenerationRequest,
    HypothesisRecord,
    ProjectRequirements,
    StructuredFailure,
)
from axiom_hive.schemas.common import AuthorizationGate
from scripts.generate_schemas import SCHEMAS

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "schemas"


def test_checked_in_schemas_are_draft_2020_12_compatible():
    schema_files = sorted(SCHEMA_DIR.glob("*.schema.json"))
    assert len(schema_files) == 7
    for path in schema_files:
        schema = json.loads(path.read_text())
        Draft202012Validator.check_schema(schema)
        assert schema["$schema"].endswith("draft/2020-12/schema")


def test_checked_in_schemas_match_strict_models():
    for filename, model in SCHEMAS.items():
        expected = model.model_json_schema(mode="validation")
        expected["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        expected["$id"] = f"https://axiom-hive.local/schemas/{filename}"
        assert json.loads((SCHEMA_DIR / filename).read_text()) == expected


def test_valid_examples_match_json_schemas():
    pairs = {
        "project-requirements.valid.json": "project-requirements.schema.json",
        "code-generation.valid.json": "code-generation.schema.json",
        "hypothesis.valid.json": "hypothesis.schema.json",
        "structured-failure.valid.json": "structured-failure.schema.json",
    }
    for example_name, schema_name in pairs.items():
        example = json.loads(
            (SCHEMA_DIR / "examples" / example_name).read_text()
        )
        schema = json.loads((SCHEMA_DIR / schema_name).read_text())
        Draft202012Validator(schema).validate(example)


def test_schema_models_reject_unstated_fields():
    invalid_cases = [
        (
            ProjectRequirements,
            {
                "project_name": "Example",
                "objective": "Bounded objective",
                "unstated_requirement": True,
            },
        ),
        (
            CodeGenerationRequest,
            {
                "objective": "Bounded objective",
                "target_repository": "local",
                "steps": [],
                "unreviewed_permission": "all",
            },
        ),
        (
            HypothesisRecord,
            {
                "statement": "Hypothesis",
                "scope": "Local test",
                "unreviewed_conclusion": True,
            },
        ),
        (
            StructuredFailure,
            {
                "error_type": "validation",
                "location": "test",
                "cause": "invalid",
                "impact": "blocked",
                "recovery_action": "STOP",
                "assumed_cause": True,
            },
        ),
    ]
    for model, payload in invalid_cases:
        with pytest.raises(PydanticValidationError):
            model.model_validate(payload)


def test_json_schema_enforces_approved_gate_human_record():
    schema = json.loads(
        (SCHEMA_DIR / "code-generation.schema.json").read_text()
    )
    document = json.loads(
        (SCHEMA_DIR / "examples" / "code-generation.valid.json").read_text()
    )
    document["authorization_gates"] = [
        {
            "gate": "execution_authorization",
            "state": "approved",
            "authorized_by": None,
            "rationale": "",
            "recorded_at": None,
        }
    ]

    errors = list(Draft202012Validator(schema).iter_errors(document))

    assert errors


def test_approval_gate_requires_a_human_record():
    with pytest.raises(PydanticValidationError):
        AuthorizationGate.model_validate(
            {
                "gate": "development_authorization",
                "state": "approved",
                "authorized_by": None,
                "rationale": "",
                "recorded_at": None,
            }
        )


def test_schema_version_cannot_be_arbitrary():
    with pytest.raises(PydanticValidationError):
        ProjectRequirements.model_validate(
            {
                "schema_version": "9.0",
                "project_name": "Project",
                "objective": "Bounded objective",
            }
        )
