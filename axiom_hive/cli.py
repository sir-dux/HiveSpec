import json
import shutil
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any

import click
import sqlalchemy as sa
from flask import Flask, current_app
from flask.cli import AppGroup
from sqlalchemy import inspect

from .domain.authorization import validate_roles
from .domain.errors import AuthorizationError
from .domain.models import Operator
from .extensions import db
from .migrations import upgrade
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
        output[table_name] = [
            {key: _json_value(value) for key, value in dict(row).items()}
            for row in rows
        ]
    return output


def _require_initialized_schema() -> None:
    tables = set(inspect(db.engine).get_table_names())
    required = {"alembic_version", "operators", "audit_events"}
    if missing := sorted(required - tables):
        raise click.ClickException(
            f"database is not initialized; missing tables: {', '.join(missing)}"
        )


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
    def create_operator(name: str, roles: str, actor: str | None) -> None:
        """Create the first local operator or a profile managed by an admin."""
        try:
            operator = OperatorService().create(
                name=name,
                roles=validate_roles(role.strip() for role in roles.split(",")),
                actor_id=actor,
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
        path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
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
        temporary = path.with_suffix(path.suffix + ".tmp")
        with sqlite3.connect(source_path) as source, sqlite3.connect(temporary) as target:
            source.backup(target)
        shutil.move(temporary, path)
        click.echo(f"Backup written to {path}")

    @hive_cli.command("verify-backup")
    @click.argument("path", type=click.Path(path_type=Path, exists=True))
    def verify_backup(path: Path) -> None:
        """Verify SQLite integrity, foreign keys, and migration state."""
        uri = f"file:{path.resolve()}?mode=ro"
        try:
            with sqlite3.connect(uri, uri=True) as connection:
                integrity = connection.execute("PRAGMA integrity_check").fetchone()
                foreign_keys = connection.execute(
                    "PRAGMA foreign_key_check"
                ).fetchall()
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
        click.echo(
            f"Backup verified: integrity ok, foreign keys ok, revision {revision[0]}"
        )

    app.cli.add_command(hive_cli)


def main() -> int:
    click.echo("Run 'flask --app axiom_hive:create_app --help' for commands.")
    return 0
