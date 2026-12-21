"""把本地重排服务的供应商从 openai 标成 llamacpp。

Ollama 本身没有 rerank 接口，现有本地重排实际是 llama.cpp 在跑。
只改本机/容器内地址的记录，云端 OpenAI 兼容重排保持不动。

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-15
"""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE retrieval_models
        SET provider = 'llamacpp'
        WHERE kind = 'rerank'
          AND provider = 'openai'
          AND (
            base_url LIKE '%127.0.0.1%'
            OR base_url LIKE '%localhost%'
            OR base_url LIKE '%host.docker.internal%'
          )
        """
    )


def downgrade() -> None:
    op.execute(
        "UPDATE retrieval_models SET provider = 'openai' WHERE provider = 'llamacpp'"
    )
