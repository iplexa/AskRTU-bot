"""add teacher_dir_id to users

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-05-28

"""
import sqlalchemy as sa
from alembic import op

revision = 'f6a7b8c9d0e1'
down_revision = 'e5f6a7b8c9d0'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('teacher_dir_id', sa.String(128), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'teacher_dir_id')
