"""Add revocable operator session versions.

Revision ID: 0004_operator_session_version
Revises: 0003_active_correction_unique
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_operator_session_version"
down_revision = "0003_active_correction_unique"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("operators")}
    if "session_version" not in columns:
        op.add_column(
            "operators",
            sa.Column("session_version", sa.Integer(), nullable=False, server_default="1"),
        )


def downgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("operators")}
    if "session_version" in columns:
        op.drop_column("operators", "session_version")
