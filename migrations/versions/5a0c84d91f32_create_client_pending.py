"""Preserve rejected client rows and their validation issues.

Revision ID: 5a0c84d91f32
Revises: 2d9b04e7a615
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "5a0c84d91f32"
down_revision = "2d9b04e7a615"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "client_pending",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("import_id", sa.Uuid(), nullable=False),
        sa.Column("row_index", sa.Text(), nullable=False),
        sa.Column("source_data", postgresql.JSONB(), nullable=False),
        sa.Column("issues", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.Text(), server_default="PENDING", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_client_id", sa.Text(), nullable=True),
        sa.CheckConstraint("status IN ('PENDING', 'RESOLVED')", name="ck_client_pending_status"),
        sa.CheckConstraint(
            "(status = 'RESOLVED') = (resolved_at IS NOT NULL)",
            name="ck_client_pending_resolution",
        ),
        sa.ForeignKeyConstraint(["import_id"], ["import_records.id"]),
        sa.ForeignKeyConstraint(["resolved_client_id"], ["clients.cliente_id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("import_id", "row_index", name="uq_client_pending_import_row"),
    )
    op.create_index("ix_client_pending_import_id", "client_pending", ["import_id"])


def downgrade() -> None:
    op.drop_index("ix_client_pending_import_id", table_name="client_pending")
    op.drop_table("client_pending")
