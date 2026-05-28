"""add admin role

Revision ID: b3f1a2c4d5e6
Revises: 8cbcfc2fa734
Create Date: 2026-05-19
"""
from alembic import op

revision = 'b3f1a2c4d5e6'
down_revision = '8cbcfc2fa734'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'admin'")


def downgrade():
    pass
