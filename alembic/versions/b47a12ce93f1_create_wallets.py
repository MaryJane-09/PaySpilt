"""create user wallets

Revision ID: b47a12ce93f1
Revises: bc5d9212ea43
Create Date: 2026-12-10

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b47a12ce93f1"
down_revision: Union[str, Sequence[str], None] = "bc5d9212ea43"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("first_name", sa.String(length=100), nullable=True))
    op.add_column("users", sa.Column("last_name", sa.String(length=100), nullable=True))
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("email_verification_token_hash", sa.String(length=64), nullable=True))
    op.add_column("users", sa.Column("email_verification_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("verification_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("password_reset_token_hash", sa.String(length=64), nullable=True))
    op.add_column("users", sa.Column("password_reset_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("password_reset_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("transfers", sa.Column("available_kobo", sa.BigInteger(), nullable=True))
    op.create_check_constraint(
        "ck_transfers_available", "transfers",
        "available_kobo IS NULL OR available_kobo >= 0",
    )
    op.add_column("beneficiaries", sa.Column("category", sa.String(length=30), server_default="other", nullable=False))
    op.add_column("beneficiaries", sa.Column("narration", sa.String(length=140), nullable=True))
    op.create_check_constraint(
        "ck_beneficiaries_category", "beneficiaries",
        "category IN ('family', 'personal', 'rent', 'utilities', 'education', 'bills', 'other')",
    )
    op.add_column("split_runs", sa.Column("remaining_kobo", sa.BigInteger(), server_default="0", nullable=False))
    op.add_column("split_runs", sa.Column("status", sa.String(length=30), server_default="pending", nullable=False))
    op.create_check_constraint("ck_split_runs_remaining", "split_runs", "remaining_kobo >= 0")
    op.create_check_constraint(
        "ck_split_runs_status", "split_runs",
        "status IN ('pending', 'successful', 'partially_completed', 'failed')",
    )
    op.add_column("users", sa.Column("country_code", sa.String(length=2), nullable=True))
    op.add_column("users", sa.Column("phone_number", sa.String(length=32), nullable=True))
    op.add_column("users", sa.Column("expected_salary_day", sa.SmallInteger(), nullable=True))
    op.create_check_constraint(
        "ck_users_expected_salary_day", "users",
        "expected_salary_day IS NULL OR expected_salary_day BETWEEN 1 AND 31",
    )
    op.create_table(
        "wallets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("target_kobo", sa.BigInteger(), nullable=True),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("currency", sa.String(length=3), server_default="NGN", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "category IN ('savings', 'emergency', 'rent', 'bills', 'education', 'travel', 'investment', 'other')",
            name="ck_wallets_category",
        ),
        sa.CheckConstraint("target_kobo IS NULL OR target_kobo > 0", name="ck_wallets_target"),
        sa.CheckConstraint("currency = 'NGN'", name="ck_wallets_currency"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_wallets_user_id"), "wallets", ["user_id"], unique=False)
    op.execute("ALTER TABLE wallets ENABLE ROW LEVEL SECURITY")

    op.add_column("split_rules", sa.Column("name", sa.String(length=100), server_default="Split rule", nullable=False))
    op.add_column("split_rules", sa.Column("wallet_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_split_rules_wallet_id_wallets", "split_rules", "wallets", ["wallet_id"], ["id"])
    op.drop_constraint("ck_split_rules_destination", "split_rules", type_="check")
    op.create_check_constraint(
        "ck_split_rules_destination",
        "split_rules",
        "(destination_type = 'beneficiary' AND beneficiary_id IS NOT NULL AND wallet_id IS NULL) OR "
        "(destination_type = 'wallet' AND wallet_id IS NOT NULL AND beneficiary_id IS NULL) OR "
        "(destination_type = 'savings' AND beneficiary_id IS NULL AND wallet_id IS NULL)",
    )
    op.create_index(
        "uq_split_rules_active_beneficiary", "split_rules", ["beneficiary_id"], unique=True,
        postgresql_where=sa.text("deleted_at IS NULL AND beneficiary_id IS NOT NULL"),
    )
    op.create_index(
        "uq_split_rules_active_wallet", "split_rules", ["wallet_id"], unique=True,
        postgresql_where=sa.text("deleted_at IS NULL AND wallet_id IS NOT NULL"),
    )
    op.create_index(
        "uq_split_rules_active_legacy_savings", "split_rules", ["user_id"], unique=True,
        postgresql_where=sa.text("deleted_at IS NULL AND destination_type = 'savings'"),
    )

    op.add_column("transfers", sa.Column("wallet_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_transfers_wallet_id_wallets", "transfers", "wallets", ["wallet_id"], ["id"])
    op.drop_constraint("ck_transfers_destination", "transfers", type_="check")
    op.create_check_constraint(
        "ck_transfers_destination", "transfers",
        "destination_type IN ('beneficiary', 'wallet', 'savings')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_transfers_available", "transfers", type_="check")
    op.drop_column("transfers", "available_kobo")
    op.drop_constraint("ck_split_runs_status", "split_runs", type_="check")
    op.drop_constraint("ck_split_runs_remaining", "split_runs", type_="check")
    op.drop_column("split_runs", "status")
    op.drop_column("split_runs", "remaining_kobo")
    op.drop_constraint("ck_transfers_destination", "transfers", type_="check")
    op.create_check_constraint(
        "ck_transfers_destination", "transfers",
        "destination_type IN ('beneficiary', 'savings')",
    )
    op.drop_constraint("fk_transfers_wallet_id_wallets", "transfers", type_="foreignkey")
    op.drop_column("transfers", "wallet_id")
    op.drop_index("uq_split_rules_active_legacy_savings", table_name="split_rules")
    op.drop_index("uq_split_rules_active_wallet", table_name="split_rules")
    op.drop_index("uq_split_rules_active_beneficiary", table_name="split_rules")
    op.drop_constraint("ck_split_rules_destination", "split_rules", type_="check")
    op.create_check_constraint(
        "ck_split_rules_destination", "split_rules",
        "(destination_type = 'beneficiary' AND beneficiary_id IS NOT NULL) OR "
        "(destination_type = 'savings' AND beneficiary_id IS NULL)",
    )
    op.drop_constraint("fk_split_rules_wallet_id_wallets", "split_rules", type_="foreignkey")
    op.drop_column("split_rules", "wallet_id")
    op.drop_column("split_rules", "name")
    op.drop_index(op.f("ix_wallets_user_id"), table_name="wallets")
    op.drop_table("wallets")
    op.drop_constraint("ck_users_expected_salary_day", "users", type_="check")
    op.drop_column("users", "expected_salary_day")
    op.drop_column("users", "phone_number")
    op.drop_column("users", "country_code")
    op.drop_column("users", "verification_sent_at")
    op.drop_column("users", "password_reset_sent_at")
    op.drop_column("users", "password_reset_expires_at")
    op.drop_column("users", "password_reset_token_hash")
    op.drop_column("users", "email_verification_expires_at")
    op.drop_column("users", "email_verification_token_hash")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "last_name")
    op.drop_column("users", "first_name")
    op.drop_constraint("ck_beneficiaries_category", "beneficiaries", type_="check")
    op.drop_column("beneficiaries", "narration")
    op.drop_column("beneficiaries", "category")
