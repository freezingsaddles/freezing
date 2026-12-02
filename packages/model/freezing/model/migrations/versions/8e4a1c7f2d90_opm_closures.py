"""Record the days OPM closed federal offices.

Revision ID: 8e4a1c7f2d90
Revises: 3b8f6d2e9a41
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op

revision = "8e4a1c7f2d90"
down_revision = "3b8f6d2e9a41"


def upgrade():
    op.create_table(
        "opm_closures",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("opm_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(255), nullable=False),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )


def downgrade():
    op.drop_table("opm_closures")
