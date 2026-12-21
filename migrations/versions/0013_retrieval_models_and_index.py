"""检索模型表、可调切片参数与索引重建状态。

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "retrieval_models",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False, server_default="ollama"),
        sa.Column("base_url", sa.String(length=500), nullable=True),
        sa.Column("api_key_encrypted", sa.Text(), nullable=True),
        sa.Column("dim", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_retrieval_models_kind", "retrieval_models", ["kind"])

    op.add_column(
        "rag_settings",
        sa.Column("embedding_model_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "rag_settings",
        sa.Column("rerank_model_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_rag_settings_embedding_model",
        "rag_settings",
        "retrieval_models",
        ["embedding_model_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_rag_settings_rerank_model",
        "rag_settings",
        "retrieval_models",
        ["rerank_model_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column(
        "rag_settings",
        sa.Column("chunk_size", sa.Integer(), nullable=False, server_default="500"),
    )
    op.add_column(
        "rag_settings",
        sa.Column("chunk_overlap", sa.Integer(), nullable=False, server_default="50"),
    )
    op.add_column(
        "rag_settings",
        sa.Column("index_signature", sa.String(length=500), nullable=True),
    )
    op.add_column("rag_settings", sa.Column("index_dim", sa.Integer(), nullable=True))
    op.add_column(
        "rag_settings",
        sa.Column("indexed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "rag_settings",
        sa.Column("reindex_status", sa.String(length=20), nullable=False, server_default="idle"),
    )
    op.add_column("rag_settings", sa.Column("reindex_error", sa.Text(), nullable=True))
    op.add_column(
        "rag_settings",
        sa.Column("reindex_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "rag_settings",
        sa.Column("reindex_finished_at", sa.DateTime(timezone=True), nullable=True),
    )

    # 把现有配置落成一条可复用的向量模型预设；旧库的向量一直是 Ollama + bge-m3
    op.execute(
        """
        INSERT INTO retrieval_models (kind, name, provider, base_url, api_key_encrypted, dim, created_at)
        SELECT 'embedding',
               COALESCE((SELECT embedding_model FROM rag_settings WHERE id = 1), 'bge-m3'),
               'ollama', NULL, NULL, 1024, now()
        """
    )
    op.execute(
        """
        UPDATE rag_settings
        SET embedding_model_id = (
            SELECT id FROM retrieval_models WHERE kind = 'embedding' ORDER BY id LIMIT 1
        )
        WHERE id = 1
        """
    )

    # 只有在配置了重排服务地址时，才生成重排模型预设
    op.execute(
        """
        INSERT INTO retrieval_models (kind, name, provider, base_url, api_key_encrypted, dim, created_at)
        SELECT 'rerank', rerank_model, 'openai', rerank_base_url, NULL, NULL, now()
        FROM rag_settings
        WHERE id = 1 AND rerank_base_url IS NOT NULL AND rerank_base_url <> ''
        """
    )
    op.execute(
        """
        UPDATE rag_settings
        SET rerank_model_id = (
            SELECT id FROM retrieval_models WHERE kind = 'rerank' ORDER BY id DESC LIMIT 1
        )
        WHERE id = 1 AND rerank_base_url IS NOT NULL AND rerank_base_url <> ''
        """
    )

    # 旧索引就是 1024 维、500/50 切片；先写进签名，避免升级后误报「需要重建」
    op.execute(
        """
        UPDATE rag_settings
        SET index_dim = 1024,
            index_signature = COALESCE(embedding_model, 'bge-m3') || '|ollama|1024|500|50'
        WHERE id = 1
        """
    )


def downgrade() -> None:
    for column in (
        "reindex_finished_at",
        "reindex_started_at",
        "reindex_error",
        "reindex_status",
        "indexed_at",
        "index_dim",
        "index_signature",
        "chunk_overlap",
        "chunk_size",
    ):
        op.drop_column("rag_settings", column)

    op.drop_constraint("fk_rag_settings_rerank_model", "rag_settings", type_="foreignkey")
    op.drop_constraint("fk_rag_settings_embedding_model", "rag_settings", type_="foreignkey")
    op.drop_column("rag_settings", "rerank_model_id")
    op.drop_column("rag_settings", "embedding_model_id")

    op.drop_index("ix_retrieval_models_kind", table_name="retrieval_models")
    op.drop_table("retrieval_models")
