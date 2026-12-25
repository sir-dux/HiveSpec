"""Prevent competing proposed corrections for one target.

Revision ID: 0003_active_correction_unique
Revises: 0002_operator_password
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_active_correction_unique"
down_revision = "0002_operator_password"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE corrections
        SET state = 'superseded_by_migration'
        WHERE id IN (
            SELECT id FROM (
                SELECT
                    id,
                    ROW_NUMBER() OVER (
                        PARTITION BY target_kind, target_id
                        ORDER BY created_at, id
                    ) AS duplicate_rank
                FROM corrections
                WHERE state = 'proposed'
            )
            WHERE duplicate_rank > 1
        )
        """
    )
    op.create_index(
        "uq_correction_proposed_target",
        "corrections",
        ["target_kind", "target_id"],
        unique=True,
        sqlite_where=sa.text("state = 'proposed'"),
    )


def downgrade() -> None:
    op.drop_index("uq_correction_proposed_target", table_name="corrections")
