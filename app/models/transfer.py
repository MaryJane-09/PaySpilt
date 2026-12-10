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


class Transfer(Base):
    __tablename__ = "transfers"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    split_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("split_runs.id"), index=True
    )
    rule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("split_rules.id")
    )
    destination_type: Mapped[str] = mapped_column(String(20))
    beneficiary_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("beneficiaries.id"), nullable=True
    )
    wallet_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("wallets.id"), nullable=True
    )
    amount_kobo: Mapped[int] = mapped_column(BigInteger)
    available_kobo: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="pending")
    reference: Mapped[str] = mapped_column(String(60), unique=True)
    provider_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        UniqueConstraint("split_run_id", "rule_id", name="uq_transfers_run_rule"),
        CheckConstraint("amount_kobo >= 0", name="ck_transfers_amount"),
        CheckConstraint(
            "available_kobo IS NULL OR available_kobo >= 0", name="ck_transfers_available"
        ),
        CheckConstraint(
            "status IN ('pending', 'awaiting_authorization', 'processing', "
            "'success', 'failed', 'reversed', 'skipped')",
            name="ck_transfers_status",
        ),
        CheckConstraint(
            "destination_type IN ('beneficiary', 'wallet', 'savings')",
            name="ck_transfers_destination",
        ),
    )
