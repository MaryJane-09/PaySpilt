"""enable row level security on users

Revision ID: 8654e83d7a8e
Revises: f754cd1f775c
Create Date: 2026-12-09 07:53:17.052379

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8654e83d7a8e'
down_revision: Union[str, Sequence[str], None] = 'f754cd1f775c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE alembic_version ENABLE ROW LEVEL SECURITY")
    

def downgrade() -> None:
    """Downgrade schema."""
    op.execute("ALTER TABLE users DISABLE ROW LEVEL SECURITY")
