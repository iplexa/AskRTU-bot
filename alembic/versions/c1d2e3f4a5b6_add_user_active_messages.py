"""add user_active_messages

Revision ID: c1d2e3f4a5b6
Revises: b3f1a2c4d5e6
Create Date: 2026-05-19 00:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = 'c1d2e3f4a5b6'
down_revision = 'b3f1a2c4d5e6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'user_active_messages',
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('message_id', sa.BigInteger(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('user_id'),
    )


def downgrade() -> None:
    op.drop_table('user_active_messages')
