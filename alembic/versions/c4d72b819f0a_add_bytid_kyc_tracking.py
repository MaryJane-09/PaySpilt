"""add Bytid hosted KYC tracking

Revision ID: c4d72b819f0a
Revises: b47a12ce93f1
Create Date: 2026-12-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4d72b819f0a"
down_revision: Union[str, Sequence[str], None] = "b47a12ce93f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("bytid_kyc_request_id", sa.String(length=100), nullable=True))
    op.add_column("users", sa.Column("bytid_kyc_event_id", sa.String(length=100), nullable=True))
    op.create_index("ix_users_bytid_kyc_request_id", "users", ["bytid_kyc_request_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_users_bytid_kyc_request_id", table_name="users")
    op.drop_column("users", "bytid_kyc_event_id")
    op.drop_column("users", "bytid_kyc_request_id")
