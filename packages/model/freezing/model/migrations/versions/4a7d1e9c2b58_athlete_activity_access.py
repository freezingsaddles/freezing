"""Athlete activity access.

Revision ID: 4a7d1e9c2b58
Revises: 8e4a1c7f2d90
Create Date: 2026-12-10
"""

import sqlalchemy as sa
from alembic import op

revision = "4a7d1e9c2b58"
down_revision = "8e4a1c7f2d90"


def upgrade():
    op.add_column("athletes", sa.Column("activity_access", sa.Boolean(), nullable=True))


def downgrade():
    op.drop_column("athletes", "activity_access")
