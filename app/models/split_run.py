import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SplitRun(Base):
    __tablename__ = "split_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    cycle_key: Mapped[str] = mapped_column(String(150))
    trigger: Mapped[str] = mapped_column(String(10))
    income_kobo: Mapped[int] = mapped_column(BigInteger)
    remaining_kobo: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String(30), default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("user_id", "cycle_key", name="uq_split_runs_user_cycle"),
        CheckConstraint("income_kobo > 0", name="ck_split_runs_income_positive"),
        CheckConstraint("remaining_kobo >= 0", name="ck_split_runs_remaining"),
        CheckConstraint(
            "status IN ('pending', 'successful', 'partially_completed', 'failed')",
            name="ck_split_runs_status",
        ),
        CheckConstraint(
            "trigger IN ('auto', 'scheduled', 'manual')", name="ck_split_runs_trigger"
        ),
    )
