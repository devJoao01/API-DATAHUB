from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class PendingClient(Base):
    """Rejected source rows retained for a later correction and validation."""

    __tablename__ = "client_pending"
    __table_args__ = (
        UniqueConstraint("import_id", "row_index", name="uq_client_pending_import_row"),
        CheckConstraint("status IN ('PENDING', 'RESOLVED')", name="ck_client_pending_status"),
        CheckConstraint(
            "(status = 'RESOLVED') = (resolved_at IS NOT NULL)",
            name="ck_client_pending_resolution",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    import_id: Mapped[UUID] = mapped_column(ForeignKey("import_records.id"), index=True)
    row_index: Mapped[str] = mapped_column(Text)
    source_data: Mapped[dict[str, str | None]] = mapped_column(JSONB)
    issues: Mapped[list[dict]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, server_default="PENDING")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_client_id: Mapped[str | None] = mapped_column(ForeignKey("clients.cliente_id"))

    corrected_data: Mapped[dict | None] = mapped_column(JSONB)
    resolution_request: Mapped[dict | None] = mapped_column(JSONB)
