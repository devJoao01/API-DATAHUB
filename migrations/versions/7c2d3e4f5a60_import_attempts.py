"""Track reprocessing generations and durable import attempts."""
import sqlalchemy as sa
from alembic import op

revision = "7c2d3e4f5a60"
down_revision = "6b1d2e3f4a50"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("import_records_content_sha256_key", "import_records", type_="unique")
    op.add_column("import_records", sa.Column("generation", sa.Integer(), server_default="0", nullable=False))
    op.add_column("import_records", sa.Column("rules_version", sa.Text(), server_default="clients-v1", nullable=False))
    op.add_column("import_records", sa.Column("reprocess_of", sa.Uuid(), nullable=True))
    op.create_check_constraint("ck_import_generation", "import_records", "generation >= 0")
    op.create_unique_constraint("uq_import_content_generation", "import_records", ["content_sha256", "generation"])
    op.create_foreign_key("fk_import_reprocess", "import_records", "import_records", ["reprocess_of"], ["id"])
    op.create_table(
        "import_attempts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("source_name", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.Text(), nullable=True),
        sa.Column("rules_version", sa.Text(), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("stage", sa.Text(), nullable=False),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("import_id", sa.Uuid(), sa.ForeignKey("import_records.id", ondelete="SET NULL"), nullable=True),
        sa.CheckConstraint("attempt_number >= 1", name="ck_attempt_number"),
        sa.CheckConstraint("status IN ('RUNNING', 'SUCCEEDED', 'FAILED', 'REUSED')", name="ck_attempt_status"),
        sa.CheckConstraint("(status = 'RUNNING') = (finished_at IS NULL)", name="ck_attempt_finished"),
        sa.CheckConstraint("finished_at IS NULL OR finished_at >= started_at", name="ck_attempt_dates"),
    )
    op.create_index("ix_import_attempts_content_sha256", "import_attempts", ["content_sha256"])
    op.create_index("ix_import_attempts_import_id", "import_attempts", ["import_id"])


def downgrade() -> None:
    # Refuse a lossy downgrade if multiple generations exist for the same file.
    op.create_unique_constraint("import_records_content_sha256_key", "import_records", ["content_sha256"])
    op.drop_table("import_attempts")
    op.drop_constraint("fk_import_reprocess", "import_records", type_="foreignkey")
    op.drop_constraint("uq_import_content_generation", "import_records", type_="unique")
    op.drop_constraint("ck_import_generation", "import_records", type_="check")
    op.drop_column("import_records", "reprocess_of")
    op.drop_column("import_records", "rules_version")
    op.drop_column("import_records", "generation")
