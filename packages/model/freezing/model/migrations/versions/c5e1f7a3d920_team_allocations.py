"""Team allocations.

Revision ID: c5e1f7a3d920
Revises: 4a7d1e9c2b58
Create Date: 2026-12-18
"""

import sqlalchemy as sa
from alembic import op

revision = "c5e1f7a3d920"
down_revision = "4a7d1e9c2b58"


def upgrade():
    op.create_table(
        "team_allocations",
        sa.Column(
            "athlete_id",
            sa.BigInteger(),
            sa.ForeignKey("athletes.id", ondelete="CASCADE"),
            primary_key=True,
            autoincrement=False,
        ),
        sa.Column("team_number", sa.Integer(), nullable=False),
        sa.Column("captain", sa.Boolean(), nullable=False, server_default=sa.false()),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index(
        "ix_team_allocations_team_number", "team_allocations", ["team_number"]
    )
    op.add_column("teams", sa.Column("number", sa.Integer(), nullable=True))
    op.create_unique_constraint("number", "teams", ["number"])


def downgrade():
    op.drop_constraint("number", "teams", type_="unique")
    op.drop_column("teams", "number")
    op.drop_table("team_allocations")
