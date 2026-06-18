"""Add correlation id and update account balance constraint

Revision ID: 1351c5564b05
Revises: 3d671d93d27a
Create Date: 2026-06-18 10:52:33.900847

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1351c5564b05'
down_revision: Union[str, None] = '3d671d93d27a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('ledger_entries', sa.Column('correlation_id', sa.String(), nullable=True))
    op.create_index(op.f('ix_ledger_entries_correlation_id'), 'ledger_entries', ['correlation_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_ledger_entries_correlation_id'), table_name='ledger_entries')
    op.drop_column('ledger_entries', 'correlation_id')

