import json
import os
import shutil
import sqlite3
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

import click
import sqlalchemy as sa
from alembic.script import ScriptDirectory
from flask import Flask, current_app
from flask.cli import AppGroup
from sqlalchemy import inspect

from .domain.audit import record_event
from .domain.authorization import require_operator, validate_roles
from .domain.errors import AuthorizationError
from .domain.models import Operator
from .extensions import db
from .migrations import _config, upgrade
from .services.operators import OperatorService


def _json_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    return value


def _database_path() -> Path:
    url = sa.make_url(current_app.config["SQLALCHEMY_DATABASE_URI"])
    if url.drivername != "sqlite":
        raise click.ClickException("backup commands currently require SQLite")
    database = db.engine.url.database
    if not database:
        raise click.ClickException("SQLite database path is not configured")
    path = Path(database).resolve()
    if not path.exists():
        raise click.ClickException(f"active SQLite database does not exist: {path}")
    return path


def _workspace_export() -> dict[str, list[dict[str, Any]]]:
    output: dict[str, list[dict[str, Any]]] = {}
    inspector = inspect(db.engine)
    for table_name in sorted(inspector.get_table_names()):
        table = sa.Table(table_name, sa.MetaData(), autoload_with=db.engine)
        rows = db.session.execute(sa.select(table)).mappings().all()
        output[table_name] = []
        for row in rows:
            document_row = {
                key: _json_value(value) for key, value in dict(row).items()
            }
            if table_name == "operators":
                document_row.pop("password_hash", None)
            output[table_name].append(document_row)
    return output


def _require_initialized_schema() -> None:
    tables = set(inspect(db.engine).get_table_names())
    required = {"alembic_version", "operators", "audit_events"}
    if missing := sorted(required - tables):
        raise click.ClickException(
            f"database is not initialized; missing tables: {', '.join(missing)}"
        )


def _head_revision() -> str:
    script = ScriptDirectory.from_config(_config())
    head = script.get_current_head()
    if head is None:
        raise click.ClickException("no migration head is configured")
    return head


def _inspect_backup(path: Path) -> tuple[str, str]:
    uri = f"file:{path.resolve()}?mode=ro"
    try:
        with sqlite3.connect(uri, uri=True) as connection:
            integrity = connection.execute("PRAGMA integrity_check").fetchone()
            foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            revision = (
                connection.execute(
                    "SELECT version_num FROM alembic_version"
                ).fetchone()
                if "alembic_version" in tables
                else None
            )
    except sqlite3.DatabaseError as exc:
        raise click.ClickException(f"backup cannot be read: {exc}") from exc
    if integrity != ("ok",) or foreign_keys:
        raise click.ClickException(
            f"integrity={integrity}; foreign key errors={len(foreign_keys)}"
        )
    if revision is None or "operators" not in tables or "audit_events" not in tables:
        raise click.ClickException("backup has incomplete schema or migration state")
    current_head = _head_revision()
    if revision[0] != current_head:
        raise click.ClickException(
            f"backup revision {revision[0]} does not match current head {current_head}"
        )
    return integrity[0], revision[0]


def register_commands(app: Flask) -> None:
    hive_cli = AppGroup("hive", help="Axiom Hive administration commands.")

    @hive_cli.command("init-db")
    def init_db() -> None:
        """Initialize or upgrade the local SQLite schema."""
        upgrade()
        click.echo("Database initialized or upgraded.")

    @hive_cli.command("operator-create")
    @click.option("--name", required=True)
    @click.option(
        "--roles",
        required=True,
        help="Comma-separated roles: observer, contributor, reviewer, approver, executor, admin.",
    )
    @click.option(
        "--actor",
        help="Existing admin operator identifier, required after bootstrap.",
    )
    @click.option(
        "--password",
        prompt=True,
        hide_input=True,
        confirmation_prompt=True,
        help="Password containing at least 12 characters.",
    )
    def create_operator(
        name: str,
        roles: str,
        actor: str | None,
        password: str,
    ) -> None:
        """Create the first local operator or a profile managed by an admin."""
        try:
            operator = OperatorService().create(
                name=name,
                roles=validate_roles(role.strip() for role in roles.split(",")),
                actor_id=actor,
                password=password,
            )
        except (AuthorizationError, ValueError) as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(f"{operator.id}\t{operator.name}\t{','.join(operator.roles)}")

    @hive_cli.command("operator-list")
    def list_operators() -> None:
        """List active local operator profiles."""
        _require_initialized_schema()
        for operator in Operator.query.filter_by(active=True).order_by(Operator.name):
            click.echo(f"{operator.id}\t{operator.name}\t{','.join(operator.roles)}")

    @hive_cli.command("operator-password")
    @click.option("--actor", required=True, help="Admin or self operator identifier.")
    @click.option("--target", required=True, help="Operator profile identifier.")
    @click.option(
        "--password",
        prompt="New password",
        hide_input=True,
        confirmation_prompt=True,
    )
    @click.option(
        "--current-password",
        hide_input=True,
        default="",
        help="Required when changing your own password.",
    )
    def change_operator_password(
        actor: str,
        target: str,
        password: str,
        current_password: str,
    ) -> None:
        """Change a password using the actor's reviewed local authority."""
        if actor == target and not current_password:
            current_password = click.prompt(
                "Current password",
                hide_input=True,
            )
        try:
            OperatorService().change_password(
                actor,
                target,
                current_password=current_password,
                new_password=password,
            )
        except (AuthorizationError, ValueError) as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(f"Password changed for operator {target}.")

    @hive_cli.command("operator-legacy-bootstrap")
    @click.option("--target", required=True, help="Legacy operator identifier.")
    @click.option(
        "--password",
        prompt="New password",
        hide_input=True,
        confirmation_prompt=True,
    )
    @click.option(
        "--yes",
        "confirmed",
        is_flag=True,
        help="Confirm local recovery after migration review.",
    )
    def bootstrap_legacy_operator(
        target: str,
        password: str,
        confirmed: bool,
    ) -> None:
        """Assign a password to a pre-authentication local operator."""
        if not confirmed:
            raise click.ClickException(
                "legacy recovery requires --yes after reviewing local access"
            )
        try:
            OperatorService().bootstrap_legacy_password(
                target,
                password=password,
            )
        except (AuthorizationError, ValueError) as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(f"Password created for legacy operator {target}.")

    @hive_cli.command("integrity-check")
    def integrity_check() -> None:
        """Run SQLite integrity and foreign-key checks."""
        _require_initialized_schema()
        integrity = db.session.execute(sa.text("PRAGMA integrity_check")).scalar_one()
        foreign_keys = db.session.execute(
            sa.text("PRAGMA foreign_key_check")
        ).all()
        if integrity != "ok" or foreign_keys:
            raise click.ClickException(
                f"integrity={integrity}; foreign key errors={len(foreign_keys)}"
            )
        click.echo("Database integrity: ok; foreign keys: ok")

    @hive_cli.command("export-json")
    @click.argument("path", type=click.Path(path_type=Path))
    @click.option("--force", is_flag=True, help="Replace an existing export file.")
    def export_json(path: Path, force: bool) -> None:
        """Export all workspace tables as one reviewable JSON document."""
        _require_initialized_schema()
        if path.exists() and not force:
            raise click.ClickException("output exists; pass --force to replace it")
        path.parent.mkdir(parents=True, exist_ok=True)
        document = {
            "format": "axiom-hive-export",
            "format_version": 1,
            "exported_at": datetime.now().isoformat(),
            "tables": _workspace_export(),
        }
        temporary = path.with_name(f".{path.name}.tmp")
        temporary.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
        temporary.chmod(0o600)
        os.replace(temporary, path)
        click.echo(f"Exported workspace to {path}")

    @hive_cli.command("backup")
    @click.argument("path", type=click.Path(path_type=Path))
    @click.option("--force", is_flag=True, help="Replace an existing backup file.")
    def backup(path: Path, force: bool) -> None:
        """Create a SQLite online backup."""
        _require_initialized_schema()
        source_path = _database_path()
        path = path.resolve()
        if path == source_path:
            raise click.ClickException("backup path cannot equal the active database")
        if path.exists() and not force:
            raise click.ClickException("backup exists; pass --force to replace it")
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary_name = tempfile.mkstemp(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
        )
        os.close(handle)
        temporary = Path(temporary_name)
        try:
            with sqlite3.connect(source_path) as source, sqlite3.connect(
                temporary
            ) as target:
                source.backup(target)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
        click.echo(f"Backup written to {path}")

    @hive_cli.command("verify-backup")
    @click.argument("path", type=click.Path(path_type=Path, exists=True))
    def verify_backup(path: Path) -> None:
        """Verify SQLite integrity, foreign keys, and migration state."""
        integrity, revision = _inspect_backup(path)
        click.echo(
            f"Backup verified: integrity {integrity}, foreign keys ok, revision {revision}"
        )

    @hive_cli.command("restore")
    @click.argument("path", type=click.Path(path_type=Path, exists=True))
    @click.option("--actor", required=True, help="Admin operator identifier.")
    @click.option(
        "--yes",
        "confirmed",
        is_flag=True,
        help="Confirm replacement of the active local database.",
    )
    def restore(path: Path, actor: str, confirmed: bool) -> None:
        """Restore a verified backup after explicit administrator confirmation."""
        _require_initialized_schema()
        operator = require_operator(actor, "manage")
        actor_id = operator.id
        if not confirmed:
            raise click.ClickException(
                "restore requires --yes after an approved recovery plan"
            )
        session_high_water = db.session.execute(
            sa.text("SELECT COALESCE(MAX(session_version), 0) FROM operators")
        ).scalar_one()
        _inspect_backup(path)
        active = _database_path()
        previous = active.with_name(f"{active.name}.before-restore")
        if previous.exists():
            raise click.ClickException(
                f"recovery copy already exists: {previous}; review and move it first"
            )
        record_event(
            actor_type="human",
            actor_id=actor_id,
            action="database.restore_requested",
            target_kind="database",
            target_id=active.name,
            details={"source": str(path.resolve())},
        )
        db.session.commit()
        db.session.remove()
        db.engine.dispose()
        shutil.copy2(active, previous)
        handle, temporary_name = tempfile.mkstemp(
            prefix=f".{active.name}.restore.",
            suffix=".tmp",
            dir=active.parent,
        )
        os.close(handle)
        temporary = Path(temporary_name)
        try:
            with sqlite3.connect(path.resolve()) as source, sqlite3.connect(
                temporary
            ) as target:
                source.backup(target)
            os.replace(temporary, active)
        finally:
            temporary.unlink(missing_ok=True)
        _inspect_backup(active)
        db.session.remove()
        db.session.execute(
            sa.text(
                "UPDATE operators "
                "SET session_version = "
                "CASE "
                "WHEN session_version > :session_high_water "
                "THEN session_version + 1 "
                "ELSE :session_high_water + 1 "
                "END"
            ),
            {"session_high_water": session_high_water},
        )
        db.session.commit()
        record_event(
            actor_type="human",
            actor_id=actor_id,
            action="database.restore_completed",
            target_kind="database",
            target_id=active.name,
            details={
                "source": str(path.resolve()),
                "previous_database": str(previous),
                "revision": _head_revision(),
            },
        )
        db.session.commit()
        click.echo(
            f"Restored {path} to {active}; previous database kept at {previous}"
        )

    @hive_cli.command("reconcile-runs")
    @click.option("--actor", required=True, help="Admin operator identifier.")
    @click.option("--older-than-minutes", type=int, default=30, show_default=True)
    def reconcile_runs(actor: str, older_than_minutes: int) -> None:
        """Convert interrupted running steps into retryable failed attempts."""
        from .services.workflows import WorkflowService

        try:
            count = WorkflowService().reconcile_interrupted_steps(
                actor,
                older_than_minutes=older_than_minutes,
            )
        except (AuthorizationError, ValueError) as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(f"Reconciled {count} interrupted step run(s).")

    app.cli.add_command(hive_cli)


def main() -> int:
    click.echo("Run 'flask --app axiom_hive:create_app --help' for commands.")
    return 0
