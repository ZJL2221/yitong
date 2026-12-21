"""删除模型启用开关。

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-13

模型管理不再提供「启用 / 禁用」：模型只要在目录里就能被选择，
不需要用的模型直接删除。列一并删掉，避免留下永远为 true 的死字段。
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("model_catalog", "enabled")


def downgrade() -> None:
    op.add_column(
        "model_catalog",
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.alter_column("model_catalog", "enabled", server_default=None)
