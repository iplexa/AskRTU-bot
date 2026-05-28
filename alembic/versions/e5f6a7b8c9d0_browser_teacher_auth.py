"""browser teacher auth

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-05-28

"""
from alembic import op
import sqlalchemy as sa

revision = 'e5f6a7b8c9d0'
down_revision = 'd4e5f6a7b8c9'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'browser_login_requests',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('token', sa.String(128), nullable=False, unique=True),
        sa.Column('teacher_user_id', sa.BigInteger, sa.ForeignKey('users.user_id'), nullable=False),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.Column('expires_at', sa.DateTime, nullable=False),
        sa.Column('confirmed_at', sa.DateTime, nullable=True),
        sa.Column('declined_at', sa.DateTime, nullable=True),
        sa.Column('used_at', sa.DateTime, nullable=True),
        sa.Column('ip_address', sa.String(64), nullable=True),
    )
    op.create_table(
        'browser_sessions',
        sa.Column('id', sa.Integer, primary_key=True, autoincrement=True),
        sa.Column('session_token', sa.String(128), nullable=False, unique=True),
        sa.Column('teacher_user_id', sa.BigInteger, sa.ForeignKey('users.user_id'), nullable=False),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.Column('expires_at', sa.DateTime, nullable=False),
        sa.Column('last_used_at', sa.DateTime, nullable=True),
        sa.Column('ip_address', sa.String(64), nullable=True),
        sa.Column('revoked_at', sa.DateTime, nullable=True),
    )


def downgrade() -> None:
    op.drop_table('browser_sessions')
    op.drop_table('browser_login_requests')
