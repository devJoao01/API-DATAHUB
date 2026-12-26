from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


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
    cpf_cnpj: Mapped[str] = mapped_column(Text, index=True)
    nome: Mapped[str] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    agencia: Mapped[str] = mapped_column(Text)
    data_cadastro: Mapped[date | None]
    status: Mapped[str] = mapped_column(Text)
    renda_mensal: Mapped[Decimal | None] = mapped_column(Numeric)
    import_id: Mapped[UUID] = mapped_column(ForeignKey("import_records.id"), index=True)

    missing_fields: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
