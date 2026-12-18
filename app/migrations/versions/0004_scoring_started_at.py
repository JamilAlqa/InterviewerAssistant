"""interviews.scoring_started_at: a stuck scoring claim can be taken over after ten minutes

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-18 16:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "interviews", sa.Column("scoring_started_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("interviews", "scoring_started_at")
