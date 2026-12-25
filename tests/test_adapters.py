import pytest

from axiom_hive.domain.errors import WorkflowError
from axiom_hive.domain.models import Operator
from axiom_hive.extensions import db
from axiom_hive.services.adapters import ADAPTERS, preview_adapter, run_adapter


def test_only_explicitly_registered_adapters_are_available():
    assert "shell" not in ADAPTERS
    assert "command" not in ADAPTERS
    with pytest.raises(WorkflowError, match="allowlisted"):
        preview_adapter("shell", {"command": "echo forbidden"})


def test_dry_run_validates_without_executing_adapter(app):
    result = run_adapter(
        "integrity_check",
        {"foreign_keys": True},
        dry_run=True,
    )

    assert result == {
        "adapter": "integrity_check",
        "description": "Check SQLite integrity and foreign-key references without mutation.",
        "side_effects": [],
        "inputs_valid": True,
        "dry_run": True,
    }


def test_adapter_input_contract_is_enforced():
    with pytest.raises(WorkflowError, match="inputs are invalid"):
        run_adapter("record_note", {"note": "", "unexpected": True}, dry_run=True)


def test_external_schema_reference_is_rejected_without_network():
    with pytest.raises(WorkflowError, match="adapter inputs are invalid"):
        preview_adapter(
            "schema_validation",
            {
                "schema": {"$ref": "http://127.0.0.1:9/schema"},
                "data": {},
            },
        )


def test_malformed_schema_is_rejected_before_execution():
    with pytest.raises(WorkflowError, match="adapter inputs are invalid"):
        preview_adapter(
            "schema_validation",
            {
                "schema": {"type": 7},
                "data": {},
            },
        )


def test_unresolved_local_schema_reference_is_rejected_before_execution():
    with pytest.raises(WorkflowError, match="adapter inputs are invalid"):
        preview_adapter(
            "schema_validation",
            {
                "schema": {"$ref": "#/$defs/missing"},
                "data": {},
            },
        )


def test_integrity_adapter_returns_read_only_checks(app):
    db.create_all()
    db.session.add(Operator(name="Local operator", roles=["observer"]))
    db.session.commit()

    result = run_adapter("integrity_check", {"foreign_keys": True})

    assert result["database_integrity"] == "ok"
    assert result["foreign_key_errors"] == []
    assert result["side_effects"] == []
