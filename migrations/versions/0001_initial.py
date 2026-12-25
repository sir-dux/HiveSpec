"""Initial Axiom Hive schema.

Revision ID: 0001_initial
Revises:
"""

from alembic import op

from axiom_hive.domain import models as _models  # noqa: F401
from axiom_hive.extensions import db

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    db.metadata.create_all(bind=op.get_bind())
    op.execute(
        """
        CREATE TRIGGER audit_events_no_update
        BEFORE UPDATE ON audit_events
        BEGIN
            SELECT RAISE(ABORT, 'audit events are append-only');
        END
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_events_no_delete
        BEFORE DELETE ON audit_events
        BEGIN
            SELECT RAISE(ABORT, 'audit events are append-only');
        END
        """
    )
    op.execute(
        """
        CREATE TRIGGER evidence_source_no_update
        BEFORE UPDATE OF source_kind, source_locator, source_text, content_hash
        ON evidence
        BEGIN
            SELECT RAISE(ABORT, 'source evidence content is immutable');
        END
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS evidence_source_no_update")
    op.execute("DROP TRIGGER IF EXISTS audit_events_no_delete")
    op.execute("DROP TRIGGER IF EXISTS audit_events_no_update")
    db.metadata.drop_all(bind=op.get_bind())
