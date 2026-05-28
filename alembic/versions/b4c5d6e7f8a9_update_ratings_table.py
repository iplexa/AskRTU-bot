"""Update ratings table: string value, add student_user_id/created_at/updated_at/source

Revision ID: b4c5d6e7f8a9
Revises: a1b2c3d4e5f6
Create Date: 2026-05-28
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = 'b4c5d6e7f8a9'
down_revision = 'a1b2c3d4e5f6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('ratings', recreate='always') as batch_op:
        batch_op.alter_column('value', type_=sa.String(32), existing_type=sa.Integer())
        batch_op.add_column(sa.Column('student_user_id', sa.BigInteger(), nullable=True))
        batch_op.add_column(sa.Column('created_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('updated_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('source', sa.String(32), nullable=True))

    conn = op.get_bind()
    conn.execute(sa.text("UPDATE ratings SET value = 'helpful' WHERE value = '1'"))
    conn.execute(sa.text("UPDATE ratings SET value = 'not_helpful' WHERE value = '-1'"))


def downgrade() -> None:
    with op.batch_alter_table('ratings', recreate='always') as batch_op:
        batch_op.drop_column('source')
        batch_op.drop_column('updated_at')
        batch_op.drop_column('created_at')
        batch_op.drop_column('student_user_id')
        batch_op.alter_column('value', type_=sa.Integer(), existing_type=sa.String(32))
