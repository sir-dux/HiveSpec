import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from jsonschema.exceptions import ValidationError as JsonSchemaValidationError
from referencing.exceptions import Unresolvable
from sqlalchemy import text

from ..domain.errors import WorkflowError
from ..domain.fingerprints import fingerprint
from ..domain.json_schema import SchemaValidationError, schema_validator
from ..extensions import db

Adapter = Callable[[dict[str, Any]], dict[str, Any]]


def validate_data_adapter(inputs: dict[str, Any]) -> dict[str, Any]:
    schema = inputs.get("schema")
    data = inputs.get("data")
    try:
        errors = sorted(
            schema_validator(schema).iter_errors(data),
            key=lambda error: (list(error.absolute_path), error.message),
        )
    except (SchemaValidationError, Unresolvable) as exc:
        raise WorkflowError(f"invalid validation schema: {exc}") from exc
    return {
        "valid": not errors,
        "errors": [
            {"path": list(error.absolute_path), "message": error.message}
            for error in errors
        ],
    }


def record_note_adapter(inputs: dict[str, Any]) -> dict[str, Any]:
    note = inputs.get("note")
    if not isinstance(note, str) or not note.strip():
        raise WorkflowError("note adapter requires a non-empty note")
    return {"recorded_note": note.strip(), "side_effects": []}


def integrity_check_adapter(inputs: dict[str, Any]) -> dict[str, Any]:
    if inputs.get("foreign_keys") is not True:
        raise WorkflowError("integrity check requires foreign_keys=true")
    integrity = db.session.execute(text("PRAGMA integrity_check")).scalar_one()
    foreign_key_errors = [
        dict(row._mapping)
        for row in db.session.execute(text("PRAGMA foreign_key_check")).all()
    ]
    return {
        "database_integrity": integrity,
        "foreign_key_errors": foreign_key_errors,
        "side_effects": [],
    }


@dataclass(frozen=True, slots=True)
class RegisteredAdapter:
    operation: Adapter
    input_schema: dict[str, Any]
    side_effects: tuple[str, ...]
    description: str


ADAPTERS: dict[str, RegisteredAdapter] = {
    "schema_validation": RegisteredAdapter(
        operation=validate_data_adapter,
        input_schema={
            "type": "object",
            "properties": {
                "schema": {"type": "object"},
                "data": {},
            },
            "required": ["schema", "data"],
            "additionalProperties": False,
        },
        side_effects=(),
        description="Validate one value against a supplied JSON Schema.",
    ),
    "record_note": RegisteredAdapter(
        operation=record_note_adapter,
        input_schema={
            "type": "object",
            "properties": {"note": {"type": "string", "minLength": 1}},
            "required": ["note"],
            "additionalProperties": False,
        },
        side_effects=(),
        description="Return an approved non-persistent note as an operation result.",
    ),
    "integrity_check": RegisteredAdapter(
        operation=integrity_check_adapter,
        input_schema={
            "type": "object",
            "properties": {"foreign_keys": {"const": True}},
            "required": ["foreign_keys"],
            "additionalProperties": False,
        },
        side_effects=(),
        description="Check SQLite integrity and foreign-key references without mutation.",
    ),
}


def _registered(name: str) -> RegisteredAdapter:
    registered = ADAPTERS.get(name)
    if registered is None:
        raise WorkflowError(f"adapter {name!r} is not allowlisted")
    return registered


def adapter_contract_fingerprint(name: str) -> str:
    registered = _registered(name)
    return fingerprint(
        {
            "description": registered.description,
            "implementation": inspect.getsource(registered.operation),
            "input_schema": registered.input_schema,
            "side_effects": registered.side_effects,
        }
    )


def preview_adapter(name: str, inputs: dict[str, Any]) -> dict[str, Any]:
    registered = _registered(name)
    try:
        schema_validator(registered.input_schema).validate(inputs)
        if name == "schema_validation":
            list(schema_validator(inputs["schema"]).iter_errors(inputs["data"]))
    except (JsonSchemaValidationError, SchemaValidationError, Unresolvable) as exc:
        message = getattr(exc, "message", str(exc))
        raise WorkflowError(f"adapter inputs are invalid: {message}") from exc
    return {
        "adapter": name,
        "description": registered.description,
        "side_effects": list(registered.side_effects),
        "inputs_valid": True,
        "dry_run": True,
    }


def run_adapter(
    name: str,
    inputs: dict[str, Any],
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    preview = preview_adapter(name, inputs)
    if dry_run:
        return preview
    return _registered(name).operation(inputs)
