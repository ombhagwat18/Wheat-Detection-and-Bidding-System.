"""mandi prices cache

Revision ID: 7c1e5a9d2b10
Revises: 402bdb4d67c3
Create Date: 2026-12-15 22:40:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '7c1e5a9d2b10'
down_revision: Union[str, None] = '402bdb4d67c3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'mandi_prices',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('arrival_date', sa.Date(), nullable=False),
        sa.Column('state', sa.String(length=80), nullable=False),
        sa.Column('district', sa.String(length=80), nullable=False),
        sa.Column('market', sa.String(length=150), nullable=False),
        sa.Column('commodity', sa.String(length=80), nullable=False),
        sa.Column('variety', sa.String(length=80), nullable=False),
        sa.Column('grade', sa.String(length=40), nullable=False),
        sa.Column('min_price', sa.Float(), nullable=True),
        sa.Column('max_price', sa.Float(), nullable=True),
        sa.Column('modal_price', sa.Float(), nullable=False),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_mandi_prices')),
        sa.UniqueConstraint('arrival_date', 'state', 'district', 'market', 'commodity', 'variety', 'grade',
                            name='uq_mandi_prices_record'),
    )
    op.create_index('ix_mandi_prices_commodity_date', 'mandi_prices', ['commodity', 'arrival_date'])


def downgrade() -> None:
    op.drop_index('ix_mandi_prices_commodity_date', table_name='mandi_prices')
    op.drop_table('mandi_prices')
