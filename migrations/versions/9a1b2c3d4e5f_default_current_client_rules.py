"""Use the current client rules version for new import records.

Revision ID: 9a1b2c3d4e5f
Revises: 8d3e4f5a6b70
"""
from alembic import op

revision = "9a1b2c3d4e5f"
down_revision = "8d3e4f5a6b70"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "import_records",
        "rules_version",
        server_default="clients-v3",
    )


def downgrade() -> None:
    op.alter_column(
        "import_records",
        "rules_version",
        server_default="clients-v1",
    )
