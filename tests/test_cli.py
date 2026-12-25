import json
from pathlib import Path

import sqlalchemy as sa

from axiom_hive.cli import _database_path
from axiom_hive.domain.models import Operator
from axiom_hive.extensions import db
from axiom_hive.services.operators import OperatorService


def test_bootstrap_and_managed_operator_creation(app, tmp_path):
    runner = app.test_cli_runner()
    initialized = runner.invoke(args=["hive", "init-db"])
    assert initialized.exit_code == 0, initialized.output

    invalid_bootstrap = runner.invoke(
        args=[
            "hive",
            "operator-create",
            "--name",
            "Observer only",
            "--roles",
            "observer",
            "--password",
            "observer-password",
        ]
    )
    assert invalid_bootstrap.exit_code != 0
    assert "must include the admin role" in invalid_bootstrap.output

    bootstrap = runner.invoke(
        args=[
            "hive",
            "operator-create",
            "--name",
            "Administrator",
            "--roles",
            "admin",
            "--password",
            "bootstrap-password",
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
            "--password",
            "unmanaged-password",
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
            "--password",
            "managed-password",
        ]
    )
    assert managed.exit_code == 0, managed.output
    assert db.session.query(Operator).count() == 2


def test_integrity_export_backup_and_verification(app, tmp_path):
    runner = app.test_cli_runner()
    runner.invoke(args=["hive", "init-db"])
    OperatorService().create(
        name="Administrator",
        roles=["admin"],
        password="administrator-password",
    )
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
    assert "password_hash" not in export["tables"]["operators"][0]
    assert (export_path.stat().st_mode & 0o777) == 0o600
    assert _database_path() == Path(db.engine.url.database).resolve()


def test_incomplete_backup_is_reported_as_an_error(app, tmp_path):
    runner = app.test_cli_runner()
    path = tmp_path / "empty.sqlite"
    path.touch()

    verified = runner.invoke(args=["hive", "verify-backup", str(path)])

    assert verified.exit_code != 0
    assert "incomplete schema" in verified.output


def test_restore_requires_confirmation_and_preserves_previous_database(
    app, tmp_path
):
    runner = app.test_cli_runner()
    runner.invoke(args=["hive", "init-db"])
    admin = OperatorService().create(
        name="Administrator",
        roles=["admin"],
        password="administrator-password",
    )
    admin_id = admin.id
    backup_path = tmp_path / "backup.sqlite"
    runner.invoke(args=["hive", "backup", str(backup_path)])
    OperatorService().change_password(
        admin_id,
        admin_id,
        current_password="administrator-password",
        new_password="current-administrator-password",
    )

    without_confirmation = runner.invoke(
        args=["hive", "restore", str(backup_path), "--actor", admin_id]
    )
    assert without_confirmation.exit_code != 0
    assert "requires --yes" in without_confirmation.output

    restored = runner.invoke(
        args=[
            "hive",
            "restore",
            str(backup_path),
            "--actor",
            admin_id,
            "--yes",
        ]
    )
    assert restored.exit_code == 0, restored.output
    assert Path(db.engine.url.database).with_name(
        f"{Path(db.engine.url.database).name}.before-restore"
    ).exists()
    assert (
        db.session.execute(
            sa.text(
                "SELECT COUNT(*) FROM audit_events "
                "WHERE action = 'database.restore_completed'"
            )
        ).scalar_one()
        == 1
    )
    restored_version = db.session.execute(
        sa.text(
            "SELECT session_version FROM operators WHERE id = :id"
        ),
        {"id": admin_id},
    ).scalar_one()
    assert restored_version == 3
