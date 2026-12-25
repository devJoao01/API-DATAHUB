"""Retain pending client resolution data and idempotent request."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "6b1d2e3f4a50"
down_revision = "5a0c84d91f32"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_clients_cpf_cnpj", "clients", ["cpf_cnpj"], unique=False)
    op.add_column("client_pending", sa.Column("corrected_data", postgresql.JSONB(), nullable=True))
    op.add_column("client_pending", sa.Column("resolution_request", postgresql.JSONB(), nullable=True))


def downgrade():
    op.drop_index("ix_clients_cpf_cnpj", table_name="clients")
    op.drop_column("client_pending", "resolution_request")
    op.drop_column("client_pending", "corrected_data")
