"""readings hourly

Revision ID: a1c4d7e92b30
Revises: ede85d8ec9b9
Create Date: 2026-12-20 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1c4d7e92b30"
down_revision: str | None = "ede85d8ec9b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "readings_hourly",
        sa.Column("device_id", sa.String(length=64), nullable=False),
        sa.Column("bucket_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("samples", sa.Integer(), nullable=False),
        sa.Column("temp_c_avg", sa.Float(), nullable=True),
        sa.Column("temp_c_min", sa.Float(), nullable=True),
        sa.Column("temp_c_max", sa.Float(), nullable=True),
        sa.Column("humidity_avg", sa.Float(), nullable=True),
        sa.Column("humidity_min", sa.Float(), nullable=True),
        sa.Column("humidity_max", sa.Float(), nullable=True),
        sa.Column("gas_raw_avg", sa.Float(), nullable=True),
        sa.Column("gas_raw_min", sa.Float(), nullable=True),
        sa.Column("gas_raw_max", sa.Float(), nullable=True),
        sa.Column("light_pct_avg", sa.Float(), nullable=True),
        sa.Column("light_pct_min", sa.Float(), nullable=True),
        sa.Column("light_pct_max", sa.Float(), nullable=True),
        sa.Column("distance_cm_avg", sa.Float(), nullable=True),
        sa.Column("distance_cm_min", sa.Float(), nullable=True),
        sa.Column("distance_cm_max", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("device_id", "bucket_start"),
    )


def downgrade() -> None:
    op.drop_table("readings_hourly")
