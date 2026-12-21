"""深度思考从全局配置下放到每个模型。

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-14

- model_catalog 增加 thinking_enabled / thinking_effort：不同模型可以各自设置。
- context_settings 删除这两个字段：思考不再是全局上下文参数。
- 升级时把原来全局开关的值迁移到当前默认模型。
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "model_catalog",
        sa.Column(
            "thinking_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )
    op.add_column(
        "model_catalog",
        sa.Column(
            "thinking_effort", sa.String(length=10), nullable=False, server_default="high"
        ),
    )
    op.alter_column("model_catalog", "thinking_enabled", server_default=None)
    op.alter_column("model_catalog", "thinking_effort", server_default=None)

    # 原来全局配置只对默认模型生效，迁移时带到默认模型上
    op.execute(
        """
        UPDATE model_catalog
        SET thinking_enabled = COALESCE(
                (SELECT thinking_enabled FROM context_settings WHERE id = 1), false
            ),
            thinking_effort = COALESCE(
                (SELECT thinking_effort FROM context_settings WHERE id = 1), 'high'
            )
        WHERE is_default = true
        """
    )

    op.drop_column("context_settings", "thinking_effort")
    op.drop_column("context_settings", "thinking_enabled")


def downgrade() -> None:
    op.add_column(
        "context_settings",
        sa.Column(
            "thinking_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )
    op.add_column(
        "context_settings",
        sa.Column(
            "thinking_effort", sa.String(length=10), nullable=False, server_default="high"
        ),
    )
    op.alter_column("context_settings", "thinking_enabled", server_default=None)
    op.alter_column("context_settings", "thinking_effort", server_default=None)

    op.execute(
        """
        UPDATE context_settings
        SET thinking_enabled = COALESCE(
                (SELECT thinking_enabled FROM model_catalog WHERE is_default = true LIMIT 1),
                false
            ),
            thinking_effort = COALESCE(
                (SELECT thinking_effort FROM model_catalog WHERE is_default = true LIMIT 1),
                'high'
            )
        WHERE id = 1
        """
    )

    op.drop_column("model_catalog", "thinking_effort")
    op.drop_column("model_catalog", "thinking_enabled")
