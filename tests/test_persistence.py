import sqlalchemy as sa
from alembic import command

from axiom_hive.domain.models import AuditEvent, Evidence, Operator
from axiom_hive.extensions import db
from axiom_hive.migrations import _config, upgrade
from axiom_hive.services.operators import OperatorService


def test_migration_creates_expected_tables(app):
    upgrade()

    inspector = sa.inspect(db.engine)
    table_names = set(inspector.get_table_names())

    assert {
        "operators",
        "projects",
        "evidence",
        "claims",
        "workflows",
        "task_runs",
        "audit_events",
        "classification_records",
        "code_generation_records",
        "source_index_records",
        "hypotheses",
        "failure_records",
    } <= table_names


def test_sqlite_foreign_keys_are_enabled(app):
    assert db.session.execute(sa.text("PRAGMA foreign_keys")).scalar_one() == 1


def test_legacy_operator_password_can_be_bootstrapped(app):
    db.create_all()
    legacy = Operator(name="Legacy administrator", roles=["admin"])
    db.session.add(legacy)
    db.session.commit()
    assert legacy.password_hash is None

    OperatorService().bootstrap_legacy_password(
        legacy.id,
        password="legacy-recovery-password",
    )

    assert legacy.password_hash is not None
    assert legacy.session_version == 2


def test_migration_can_be_rehearsed_from_base(app):
    upgrade()
    config = _config()
    command.downgrade(config, "base")
    assert "operators" not in set(sa.inspect(db.engine).get_table_names())

    command.upgrade(config, "head")
    assert "operators" in set(sa.inspect(db.engine).get_table_names())


def test_correction_migration_resolves_existing_duplicates(app):
    config = _config()
    command.upgrade(config, "0002_operator_password")
    operator = Operator(name="Legacy correction author", roles=["contributor"])
    db.session.add(operator)
    db.session.commit()
    for correction_id in ("correction-1", "correction-2"):
        db.session.execute(
            sa.text(
                "INSERT INTO corrections "
                "(id, target_kind, target_id, proposed_replacement, reason, "
                "evidence_reference, state, created_by, created_at) "
                "VALUES (:id, 'claim', 'target-1', 'Replacement', 'Reason', "
                "'', 'proposed', :author, CURRENT_TIMESTAMP)"
            ),
            {"id": correction_id, "author": operator.id},
        )
    db.session.commit()

    command.upgrade(config, "head")

    proposed = db.session.execute(
        sa.text(
            "SELECT COUNT(*) FROM corrections "
            "WHERE state = 'proposed' AND target_id = 'target-1'"
        )
    ).scalar_one()
    assert proposed == 1


def test_audit_events_cannot_be_updated_or_deleted(app):
    upgrade()
    event = AuditEvent(
        action="test",
        target_kind="test",
        target_id="target",
        correlation_id="correlation",
    )
    db.session.add(event)
    db.session.commit()

    with db.session.begin_nested():
        event.action = "changed"
        try:
            db.session.flush()
        except sa.exc.IntegrityError:
            db.session.rollback()
        else:
            raise AssertionError("audit update was accepted")

    db.session.refresh(event)
    db.session.delete(event)
    try:
        db.session.commit()
    except sa.exc.IntegrityError:
        db.session.rollback()
    else:
        raise AssertionError("audit deletion was accepted")


def test_captured_evidence_source_cannot_change(app):
    upgrade()
    operator = Operator(name="Evidence operator", roles=["contributor"])
    db.session.add(operator)
    db.session.flush()
    project_id = "0" * 32
    db.session.execute(
        sa.text(
            "INSERT INTO projects "
            "(id, name, purpose, status, owner_operator_id, created_at, updated_at) "
            "VALUES (:id, 'Test', '', 'draft', :owner, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ),
        {"id": project_id, "owner": operator.id},
    )
    evidence = Evidence(
        project_id=project_id,
        title="Source",
        source_kind="document",
        source_locator="fixture:1",
        source_text="original",
        content_hash="a" * 64,
        created_by=operator.id,
    )
    db.session.add(evidence)
    db.session.commit()

    evidence.source_text = "changed"
    try:
        db.session.commit()
    except sa.exc.IntegrityError:
        db.session.rollback()
    else:
        raise AssertionError("source evidence change was accepted")

    db.session.refresh(evidence)
    assert evidence.source_text == "original"
