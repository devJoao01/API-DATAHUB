from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.modules.imports.constants import RULES_VERSION


class ImportExecution(Base):
    """One tracked source file; its content identifies the logical import."""

    __tablename__ = "import_records"
    __table_args__ = (
        UniqueConstraint("content_sha256", "generation", name="uq_import_content_generation"),
        CheckConstraint("generation >= 0", name="ck_import_generation"),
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
    content_sha256: Mapped[str] = mapped_column(Text)
    generation: Mapped[int] = mapped_column(Integer, server_default="0")
    rules_version: Mapped[str] = mapped_column(Text, server_default=RULES_VERSION)
    reprocess_of: Mapped[UUID | None] = mapped_column(ForeignKey("import_records.id", name="fk_import_reprocess"))
    status: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    total_rows: Mapped[int] = mapped_column(BigInteger)
    saved_rows: Mapped[int] = mapped_column(BigInteger, server_default="0")
    rejected_rows: Mapped[int] = mapped_column(BigInteger, server_default="0")
