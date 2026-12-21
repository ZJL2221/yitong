"""清理模型展示名称，并记录用户自己选的模型。

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-13

- model_catalog.display_name：界面上已经不再录入，历史值也成了冗余数据，直接删列。
- user_settings.model_id：聊天框的快速切换写在这里，为空时用全局默认模型。
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("model_catalog", "display_name")

    op.add_column("user_settings", sa.Column("model_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_user_settings_model",
        "user_settings",
        "model_catalog",
        ["model_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_user_settings_model", "user_settings", type_="foreignkey")
    op.drop_column("user_settings", "model_id")

    op.add_column(
        "model_catalog", sa.Column("display_name", sa.String(length=200), nullable=True)
    )
