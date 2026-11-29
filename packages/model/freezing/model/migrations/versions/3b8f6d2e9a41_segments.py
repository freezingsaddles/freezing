"""Record segments' shape and where each effort falls in its ride.

Revision ID: 3b8f6d2e9a41
Revises: 5d0c3e8a1b72
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "3b8f6d2e9a41"
down_revision = "5d0c3e8a1b72"


def upgrade():
    op.create_table(
        "segments",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("distance", sa.Double(), nullable=True),
        sa.Column("average_grade", sa.Float(), nullable=True),
        sa.Column("maximum_grade", sa.Float(), nullable=True),
        sa.Column("elevation_high", sa.Double(), nullable=True),
        sa.Column("elevation_low", sa.Double(), nullable=True),
        sa.Column("climb_category", sa.Integer(), nullable=True),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.add_column("ride_efforts", sa.Column("start_index", sa.Integer(), nullable=True))
    op.add_column("ride_efforts", sa.Column("end_index", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("ride_efforts", "end_index")
    op.drop_column("ride_efforts", "start_index")
    op.drop_table("segments")
