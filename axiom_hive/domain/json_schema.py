from collections.abc import Mapping
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Registry


class SchemaValidationError(ValueError):
    pass


def _check_references(value: Any) -> None:
    if isinstance(value, Mapping):
        for key, child in value.items():
            if key in {"$ref", "$dynamicRef"} and (
                not isinstance(child, str) or not child.startswith("#")
            ):
                raise SchemaValidationError(
                    "external and relative schema references are not permitted"
                )
            _check_references(child)
    elif isinstance(value, list):
        for child in value:
            _check_references(child)


def schema_validator(schema: Any) -> Draft202012Validator:
    if not isinstance(schema, dict):
        raise SchemaValidationError("schema must be a JSON object")
    _check_references(schema)
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise SchemaValidationError(f"invalid JSON Schema: {exc.message}") from exc
    return Draft202012Validator(schema, registry=Registry())
