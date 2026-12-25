import json
from pathlib import Path

from axiom_hive.cli import _database_path
from axiom_hive.domain.models import Operator
from axiom_hive.extensions import db
from axiom_hive.services.operators import OperatorService


def test_bootstrap_and_managed_operator_creation(app, tmp_path):
    runner = app.test_cli_runner()
    initialized = runner.invoke(args=["hive", "init-db"])
    assert initialized.exit_code == 0, initialized.output

    bootstrap = runner.invoke(
        args=[
            "hive",
            "operator-create",
            "--name",
            "Administrator",
            "--roles",
            "admin",
        ]
    )
    assert bootstrap.exit_code == 0, bootstrap.output
    admin_id = bootstrap.output.split()[0]

    missing_actor = runner.invoke(
        args=[
            "hive",
            "operator-create",
            "--name",
            "Unmanaged",
            "--roles",
            "observer",
        ]
    )
    assert missing_actor.exit_code != 0
    assert "requires an existing admin" in missing_actor.output

    managed = runner.invoke(
        args=[
            "hive",
            "operator-create",
            "--name",
            "Observer",
            "--roles",
            "observer",
            "--actor",
            admin_id,
        ]
    )
    assert managed.exit_code == 0, managed.output
    assert db.session.query(Operator).count() == 2


def test_integrity_export_backup_and_verification(app, tmp_path):
    runner = app.test_cli_runner()
    runner.invoke(args=["hive", "init-db"])
    OperatorService().create(name="Administrator", roles=["admin"])
    export_path = tmp_path / "workspace.json"
    backup_path = tmp_path / "backup.sqlite"

    integrity = runner.invoke(args=["hive", "integrity-check"])
    exported = runner.invoke(args=["hive", "export-json", str(export_path)])
    backed_up = runner.invoke(args=["hive", "backup", str(backup_path)])
    verified = runner.invoke(args=["hive", "verify-backup", str(backup_path)])

    assert integrity.exit_code == 0, integrity.output
    assert "Database integrity: ok" in integrity.output
    assert exported.exit_code == 0, exported.output
    assert backed_up.exit_code == 0, backed_up.output
    assert verified.exit_code == 0, verified.output
    export = json.loads(export_path.read_text())
    assert export["format"] == "axiom-hive-export"
    assert export["tables"]["operators"][0]["roles"] == ["admin"]
    assert _database_path() == Path(db.engine.url.database).resolve()


def test_incomplete_backup_is_reported_as_an_error(app, tmp_path):
    runner = app.test_cli_runner()
    path = tmp_path / "empty.sqlite"
    path.touch()

    verified = runner.invoke(args=["hive", "verify-backup", str(path)])

    assert verified.exit_code != 0
    assert "incomplete schema" in verified.output
