"""Add password authentication to operator profiles.

Revision ID: 0002_operator_password
Revises: 0001_initial
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_operator_password"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("operators")}
    if "password_hash" not in columns:
        op.add_column(
            "operators",
            sa.Column("password_hash", sa.String(length=255), nullable=True),
        )


def downgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("operators")}
    if "password_hash" in columns:
        op.drop_column("operators", "password_hash")
