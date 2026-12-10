import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, SmallInteger, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(200))
    first_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    last_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    email_verification_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    email_verification_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    password_reset_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    password_reset_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    password_reset_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    phone_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    expected_salary_day: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    kyc_status: Mapped[str] = mapped_column(String(20), default="unverified")
    kyc_tier: Mapped[int] = mapped_column(SmallInteger, default=0)
    bytid_kyc_request_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    bytid_kyc_event_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    bytid_verified_id_masked: Mapped[str | None] = mapped_column(String(32), nullable=True)
    bytid_verified_id_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "kyc_status IN ('unverified', 'pending', 'verified', 'rejected')",
            name="ck_users_kyc_status",
        ),
        CheckConstraint("kyc_tier IN (0, 1, 2)", name="ck_users_kyc_tier"),
        CheckConstraint(
            "expected_salary_day IS NULL OR expected_salary_day BETWEEN 1 AND 31",
            name="ck_users_expected_salary_day",
        ),
    )

    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None
