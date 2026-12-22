from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ValidationResultRecord(Base):
    """Aggregate validation report; contains no source paths or row values."""

    __tablename__ = "validation_results"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    clients: Mapped[dict] = mapped_column(JSONB)
