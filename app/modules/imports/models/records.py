from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Numeric, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ImportExecution(Base):
    """One tracked source file; its content identifies the logical import."""

    __tablename__ = "import_records"
    __table_args__ = (
        CheckConstraint("source_name ~ '[^[:space:]]'", name="ck_import_source_name"),
        CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_import_content_sha256"),
        CheckConstraint("status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'PARTIAL', 'FAILED')", name="ck_import_status"),
        CheckConstraint("total_rows >= 0 AND saved_rows >= 0 AND rejected_rows >= 0 AND saved_rows + rejected_rows <= total_rows", name="ck_import_counts"),
        CheckConstraint("(status IN ('COMPLETED', 'PARTIAL', 'FAILED')) = (finished_at IS NOT NULL)", name="ck_import_finished_status"),
        CheckConstraint("finished_at IS NULL OR finished_at >= started_at", name="ck_import_dates"),
        CheckConstraint("status NOT IN ('COMPLETED', 'PARTIAL') OR saved_rows + rejected_rows = total_rows", name="ck_import_finished_counts"),
        CheckConstraint("status != 'COMPLETED' OR rejected_rows = 0", name="ck_import_completed"),
        CheckConstraint("status != 'PARTIAL' OR rejected_rows > 0", name="ck_import_partial"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    source_name: Mapped[str] = mapped_column(Text)
    content_sha256: Mapped[str] = mapped_column(Text, unique=True)
    status: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    total_rows: Mapped[int] = mapped_column(BigInteger)
    saved_rows: Mapped[int] = mapped_column(BigInteger, server_default="0")
    rejected_rows: Mapped[int] = mapped_column(BigInteger, server_default="0")


class Client(Base):
    """Normalized clients identified by the source customer key."""

    __tablename__ = "clients"
    __table_args__ = (
        CheckConstraint("cliente_id ~ '[^[:space:]]'", name="ck_client_id"),
        CheckConstraint("nome ~ '[^[:space:]]'", name="ck_client_name"),
        CheckConstraint("(tipo_pessoa = 'PF' AND cpf_cnpj ~ '^[0-9]{11}$') OR (tipo_pessoa = 'PJ' AND cpf_cnpj ~ '^[0-9]{14}$')", name="ck_client_document"),
        CheckConstraint("agencia ~ '^[0-9]{4}$'", name="ck_client_agency"),
        CheckConstraint("status IN ('ATIVO', 'INATIVO', 'SUSPENSO')", name="ck_client_status"),
        CheckConstraint("renda_mensal >= 0 AND renda_mensal != 'NaN'::numeric AND renda_mensal != 'Infinity'::numeric", name="ck_client_income"),
    )

    cliente_id: Mapped[str] = mapped_column(Text, primary_key=True)
    tipo_pessoa: Mapped[str] = mapped_column(Text)
    cpf_cnpj: Mapped[str] = mapped_column(Text)
    nome: Mapped[str] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    agencia: Mapped[str] = mapped_column(Text)
    data_cadastro: Mapped[date | None]
    status: Mapped[str] = mapped_column(Text)
    renda_mensal: Mapped[Decimal | None] = mapped_column(Numeric)
    import_id: Mapped[UUID] = mapped_column(ForeignKey("import_records.id"), index=True)

    missing_fields: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
