"""matches and trend_points keep their history when a role is deleted (RESTRICT)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-18 14:00:00.000000
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

FKS = {
    "matches": "fk_matches_role_id_roles",
    "trend_points": "fk_trend_points_role_id_roles",
}


def _recreate(ondelete: str) -> None:
    for table, name in FKS.items():
        op.drop_constraint(name, table, type_="foreignkey")
        op.create_foreign_key(name, table, "roles", ["role_id"], ["id"], ondelete=ondelete)


def upgrade() -> None:
    _recreate("RESTRICT")


def downgrade() -> None:
    _recreate("CASCADE")
