"""llm_calls: cache creation tokens, keep rows when an interview is deleted

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-18 13:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

FK = "fk_llm_calls_interview_id_interviews"


def upgrade() -> None:
    op.add_column(
        "llm_calls",
        sa.Column("cache_creation_tokens", sa.Integer(), server_default="0", nullable=False),
    )
    op.drop_constraint(FK, "llm_calls", type_="foreignkey")
    op.create_foreign_key(
        FK, "llm_calls", "interviews", ["interview_id"], ["id"], ondelete="SET NULL"
    )


def downgrade() -> None:
    op.drop_constraint(FK, "llm_calls", type_="foreignkey")
    op.create_foreign_key(
        FK, "llm_calls", "interviews", ["interview_id"], ["id"], ondelete="CASCADE"
    )
    op.drop_column("llm_calls", "cache_creation_tokens")
