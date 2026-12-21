"""删除 attachments.chunk_count。

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-13

附件属于用户输入，解析成文本后直接拼进消息，不再切片入库，
这个统计列已经没有意义。老库里该列还在，所以用 IF EXISTS 兼容新库。
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE attachments DROP COLUMN IF EXISTS chunk_count")


def downgrade() -> None:
    op.execute(
        "ALTER TABLE attachments "
        "ADD COLUMN IF NOT EXISTS chunk_count INTEGER NOT NULL DEFAULT 0"
    )
