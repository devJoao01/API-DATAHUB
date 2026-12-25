"""Durable audit of attempts, independent from the imported data transaction."""
from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ImportAttempt(Base):
    __tablename__ = "import_attempts"
    __table_args__ = (
        CheckConstraint("attempt_number >= 1", name="ck_attempt_number"),
        CheckConstraint("status IN ('RUNNING', 'SUCCEEDED', 'FAILED', 'REUSED')", name="ck_attempt_status"),
        CheckConstraint("(status = 'RUNNING') = (finished_at IS NULL)", name="ck_attempt_finished"),
        CheckConstraint("finished_at IS NULL OR finished_at >= started_at", name="ck_attempt_dates"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    source_name: Mapped[str] = mapped_column(Text)
    content_sha256: Mapped[str | None] = mapped_column(Text, index=True)
    rules_version: Mapped[str] = mapped_column(Text)
    attempt_number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text)
    stage: Mapped[str] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    import_id: Mapped[UUID | None] = mapped_column(ForeignKey("import_records.id", ondelete="SET NULL"), index=True)
