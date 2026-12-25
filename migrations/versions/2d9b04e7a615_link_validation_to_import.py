"""Link validation summaries to committed client imports.

Revision ID: 2d9b04e7a615
Revises: 849c7cb83181
"""
import sqlalchemy as sa
from alembic import op

revision = "2d9b04e7a615"
down_revision = "849c7cb83181"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("validation_results", sa.Column("import_id", sa.Uuid(), nullable=True))
    op.add_column("validation_results", sa.Column("clients_persisted", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_foreign_key("fk_validation_import", "validation_results", "import_records", ["import_id"], ["id"])
    op.create_unique_constraint("uq_validation_import", "validation_results", ["import_id"])


def downgrade() -> None:
    op.drop_constraint("uq_validation_import", "validation_results", type_="unique")
    op.drop_constraint("fk_validation_import", "validation_results", type_="foreignkey")
    op.drop_column("validation_results", "clients_persisted")
    op.drop_column("validation_results", "import_id")
