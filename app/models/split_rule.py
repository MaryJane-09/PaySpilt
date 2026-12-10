import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SplitRule(Base):
    __tablename__ = "split_rules"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    destination_type: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(100), default="Split rule")
    beneficiary_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("beneficiaries.id"), nullable=True
    )
    wallet_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("wallets.id"), nullable=True
    )
    rule_type: Mapped[str] = mapped_column(String(12))
    amount_kobo: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    basis_points: Mapped[int | None] = mapped_column(Integer, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, default=10)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "(rule_type = 'fixed' AND amount_kobo > 0 AND basis_points IS NULL) OR "
            "(rule_type = 'percentage' AND basis_points BETWEEN 1 AND 10000 "
            "AND amount_kobo IS NULL)",
            name="ck_split_rules_value",
        ),
        CheckConstraint(
            "(destination_type = 'beneficiary' AND beneficiary_id IS NOT NULL) OR "
            "(destination_type = 'wallet' AND wallet_id IS NOT NULL AND beneficiary_id IS NULL) OR "
            "(destination_type = 'savings' AND beneficiary_id IS NULL AND wallet_id IS NULL)",
            name="ck_split_rules_destination",
        ),
        Index(
            "uq_split_rules_active_beneficiary", "beneficiary_id", unique=True,
            postgresql_where=text("deleted_at IS NULL AND beneficiary_id IS NOT NULL"),
        ),
        Index(
            "uq_split_rules_active_wallet", "wallet_id", unique=True,
            postgresql_where=text("deleted_at IS NULL AND wallet_id IS NOT NULL"),
        ),
        Index(
            "uq_split_rules_active_legacy_savings", "user_id", unique=True,
            postgresql_where=text("deleted_at IS NULL AND destination_type = 'savings'"),
        ),
    )
