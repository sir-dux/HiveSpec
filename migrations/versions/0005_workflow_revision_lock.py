"""Track workflow definition authorship and draft revisions.

Revision ID: 0005_workflow_revision_lock
Revises: 0004_operator_session_version
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_workflow_revision_lock"
down_revision = "0004_operator_session_version"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("workflows")}
    if "definition_author_id" not in columns:
        op.add_column(
            "workflows",
            sa.Column("definition_author_id", sa.String(length=32), nullable=True),
        )
        op.execute(
            "UPDATE workflows SET definition_author_id = created_by "
            "WHERE definition_author_id IS NULL"
        )
    if "draft_revision" not in columns:
        op.add_column(
            "workflows",
            sa.Column("draft_revision", sa.Integer(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("workflows")}
    if "draft_revision" in columns:
        op.drop_column("workflows", "draft_revision")
    # Keep definition_author_id because fresh installations created it with the
    # initial metadata and SQLite cannot drop a column referenced by a foreign key
    # without rebuilding the table. It is harmless at revision 0004.
