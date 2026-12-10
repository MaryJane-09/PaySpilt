"""add salary account and confirmed salary payment records

Revision ID: 9d81c6e4207b
Revises: c4d72b819f0a
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9d81c6e4207b"
down_revision: Union[str, Sequence[str], None] = "c4d72b819f0a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("bytid_verified_id_masked", sa.String(length=32), nullable=True))
    op.add_column("users", sa.Column("bytid_verified_id_type", sa.String(length=20), nullable=True))
    op.create_table(
        "salary_accounts",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("account_reference", sa.String(length=100), nullable=False),
        sa.Column("account_number", sa.String(length=20), nullable=True),
        sa.Column("account_name", sa.String(length=100), nullable=True),
        sa.Column("bank_name", sa.String(length=100), nullable=True),
        sa.Column("bank_code", sa.String(length=20), nullable=True),
        sa.Column("provider_reservation_reference", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
        sa.UniqueConstraint("account_reference"),
        sa.CheckConstraint("status IN ('pending', 'active', 'failed')", name="ck_salary_accounts_status"),
    )
    op.create_table(
        "salary_payments",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("salary_account_id", sa.UUID(), nullable=False),
        sa.Column("transaction_reference", sa.String(length=100), nullable=False),
        sa.Column("payment_reference", sa.String(length=100), nullable=True),
        sa.Column("amount_kobo", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="confirmed", nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["salary_account_id"], ["salary_accounts.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("transaction_reference"),
        sa.CheckConstraint("amount_kobo > 0", name="ck_salary_payments_amount"),
        sa.CheckConstraint("status IN ('confirmed', 'reversed')", name="ck_salary_payments_status"),
    )
    op.create_index("ix_salary_payments_user_id", "salary_payments", ["user_id"])
    op.create_index("ix_salary_payments_salary_account_id", "salary_payments", ["salary_account_id"])


def downgrade() -> None:
    op.drop_index("ix_salary_payments_salary_account_id", table_name="salary_payments")
    op.drop_index("ix_salary_payments_user_id", table_name="salary_payments")
    op.drop_table("salary_payments")
    op.drop_table("salary_accounts")
    op.drop_column("users", "bytid_verified_id_type")
    op.drop_column("users", "bytid_verified_id_masked")
