"""device variant and capabilities

Revision ID: b7e3c5a1d482
Revises: a1c4d7e92b30
Create Date: 2026-12-20 14:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b7e3c5a1d482"
down_revision: str | None = "a1c4d7e92b30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("devices", sa.Column("variant", sa.String(length=32), nullable=True))
    op.add_column(
        "devices", sa.Column("capabilities", postgresql.JSONB(astext_type=sa.Text()), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("devices", "capabilities")
    op.drop_column("devices", "variant")
