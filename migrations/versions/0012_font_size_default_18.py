"""字号默认值改为 18，并把旧默认值同步过来。

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-14
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "user_settings",
        "font_size",
        existing_type=sa.Integer(),
        server_default="18",
    )
    # 15 是旧默认值：没有单独调整过的用户跟着升到 18，其他值保持不动
    op.execute("UPDATE user_settings SET font_size = 18 WHERE font_size = 15")


def downgrade() -> None:
    op.alter_column(
        "user_settings",
        "font_size",
        existing_type=sa.Integer(),
        server_default="15",
    )
