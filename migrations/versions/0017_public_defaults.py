"""对外发布的默认值：RAG 默认关闭、不预置模型、600/80 切片。

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 新装环境默认不开启检索，管理员配置好向量模型后再打开
    op.alter_column(
        "rag_settings", "enabled", server_default=sa.text("false"), existing_type=sa.Boolean()
    )
    op.alter_column(
        "rag_settings", "chunk_size", server_default="600", existing_type=sa.Integer()
    )
    op.alter_column(
        "rag_settings", "chunk_overlap", server_default="80", existing_type=sa.Integer()
    )

    op.execute("UPDATE rag_settings SET enabled = false")
    op.execute("UPDATE rag_settings SET chunk_size = 600, chunk_overlap = 80")

    # 0013 会把旧库的 bge-m3/1024 落成一条预设，这是发布前本地环境的信息。
    # 只在还没建过索引时清掉，避免误删已经投入使用的配置。
    op.execute(
        """
        UPDATE rag_settings
        SET embedding_model_id = NULL,
            embedding_model = '',
            index_dim = NULL,
            index_signature = NULL,
            indexed_at = NULL
        WHERE id = 1
          AND NOT EXISTS (SELECT 1 FROM chunks)
          AND embedding_model_id IN (
              SELECT id FROM retrieval_models
              WHERE kind = 'embedding'
                AND name = 'bge-m3'
                AND provider = 'ollama'
                AND dim = 1024
                AND base_url IS NULL
                AND api_key_encrypted IS NULL
          )
        """
    )
    op.execute(
        """
        DELETE FROM retrieval_models
        WHERE kind = 'embedding'
          AND name = 'bge-m3'
          AND provider = 'ollama'
          AND dim = 1024
          AND base_url IS NULL
          AND api_key_encrypted IS NULL
          AND NOT EXISTS (SELECT 1 FROM chunks)
        """
    )


def downgrade() -> None:
    op.alter_column(
        "rag_settings", "chunk_overlap", server_default="50", existing_type=sa.Integer()
    )
    op.alter_column(
        "rag_settings", "chunk_size", server_default="500", existing_type=sa.Integer()
    )
    op.alter_column(
        "rag_settings", "enabled", server_default=sa.text("true"), existing_type=sa.Boolean()
    )
