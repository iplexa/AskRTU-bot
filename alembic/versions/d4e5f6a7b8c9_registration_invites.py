"""registration profile fields and teacher invites

Revision ID: d4e5f6a7b8c9
Revises: c1d2e3f4a5b6
Create Date: 2026-05-28 00:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = 'd4e5f6a7b8c9'
down_revision = 'c1d2e3f4a5b6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('max_id', sa.BigInteger(), nullable=True))
    op.add_column('users', sa.Column('full_name', sa.String(length=256), nullable=True))
    op.add_column('users', sa.Column('phone', sa.String(length=32), nullable=True))
    op.add_column('users', sa.Column('student_group', sa.String(length=64), nullable=True))
    op.add_column('users', sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('true')))
    op.add_column('users', sa.Column('phone_confirmed_at', sa.DateTime(), nullable=True))
    op.add_column('users', sa.Column('terms_accepted_at', sa.DateTime(), nullable=True))
    op.add_column('users', sa.Column('terms_version', sa.String(length=32), nullable=True))
    op.add_column('users', sa.Column('privacy_version', sa.String(length=32), nullable=True))
    op.execute("UPDATE users SET max_id = user_id WHERE max_id IS NULL")
    op.create_index('ix_users_max_id', 'users', ['max_id'], unique=False)
    op.create_index('ix_users_phone', 'users', ['phone'], unique=False)

    op.create_table(
        'teacher_invites',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('token', sa.String(length=128), nullable=False),
        sa.Column('teacher_full_name', sa.String(length=256), nullable=False),
        sa.Column('target_max_id', sa.BigInteger(), nullable=True),
        sa.Column('created_by_admin_id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('used_at', sa.DateTime(), nullable=True),
        sa.Column('used_by_user_id', sa.BigInteger(), nullable=True),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
        sa.Column('comment', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token'),
    )


def downgrade() -> None:
    op.drop_table('teacher_invites')
    op.drop_index('ix_users_phone', table_name='users')
    op.drop_index('ix_users_max_id', table_name='users')
    op.drop_column('users', 'privacy_version')
    op.drop_column('users', 'terms_version')
    op.drop_column('users', 'terms_accepted_at')
    op.drop_column('users', 'phone_confirmed_at')
    op.drop_column('users', 'is_active')
    op.drop_column('users', 'student_group')
    op.drop_column('users', 'phone')
    op.drop_column('users', 'full_name')
    op.drop_column('users', 'max_id')
