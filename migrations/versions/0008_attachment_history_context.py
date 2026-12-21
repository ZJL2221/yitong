"""附件归属消息 + 上下文预算与思考模式。

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-14

- attachments.message_id：发送后挂到对应的用户消息上；为空表示本轮待发送附件。
  已发送附件进入历史消息预算，模型在后续轮次仍能看到附件内容。
- context_settings 新增附件、检索、长期记忆、工具轮数与深度思考配置；
  默认上下文从 16000 提到 32000，历史从 4000 提到 6000。
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("attachments", sa.Column("message_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_attachments_message",
        "attachments",
        "messages",
        ["message_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_attachments_message_id", "attachments", ["message_id"])

    op.add_column(
        "context_settings",
        sa.Column("attachment_tokens", sa.Integer(), nullable=False, server_default="8000"),
    )
    op.add_column(
        "context_settings",
        sa.Column("retrieval_tokens", sa.Integer(), nullable=False, server_default="5000"),
    )
    op.add_column(
        "context_settings",
        sa.Column(
            "long_term_memory_tokens", sa.Integer(), nullable=False, server_default="2000"
        ),
    )
    op.add_column(
        "context_settings",
        sa.Column("tool_max_rounds", sa.Integer(), nullable=False, server_default="3"),
    )
    op.add_column(
        "context_settings",
        sa.Column(
            "thinking_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )
    op.add_column(
        "context_settings",
        sa.Column(
            "thinking_effort",
            sa.String(length=10),
            nullable=False,
            server_default="high",
        ),
    )
    for column in (
        "attachment_tokens",
        "retrieval_tokens",
        "long_term_memory_tokens",
        "tool_max_rounds",
        "thinking_enabled",
        "thinking_effort",
    ):
        op.alter_column("context_settings", column, server_default=None)

    # 已有配置只在仍是旧默认值时升级，管理员改过的值保持不动
    op.execute(
        "UPDATE context_settings SET max_context_tokens = 32000 "
        "WHERE max_context_tokens = 16000"
    )
    op.execute(
        "UPDATE context_settings SET max_history_tokens = 6000 "
        "WHERE max_history_tokens = 4000"
    )

    # 老附件回填：挂到上传之后最近的一条用户消息；找不到说明它从未发送过，保持待发送
    op.execute(
        """
        UPDATE attachments
        SET message_id = (
            SELECT m.id
            FROM messages m
            WHERE m.session_id = attachments.session_id
              AND m.role = 'user'
              AND m.created_at >= attachments.created_at
            ORDER BY m.created_at ASC, m.id ASC
            LIMIT 1
        )
        WHERE message_id IS NULL
        """
    )


def downgrade() -> None:
    op.drop_index("ix_attachments_message_id", table_name="attachments")
    op.drop_constraint("fk_attachments_message", "attachments", type_="foreignkey")
    op.drop_column("attachments", "message_id")

    for column in (
        "thinking_effort",
        "thinking_enabled",
        "tool_max_rounds",
        "long_term_memory_tokens",
        "retrieval_tokens",
        "attachment_tokens",
    ):
        op.drop_column("context_settings", column)
