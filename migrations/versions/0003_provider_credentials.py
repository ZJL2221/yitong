"""供应商级密钥：新增 providers 表，模型改为引用供应商。

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-13

背景：原来 api_key_encrypted / base_url 存在每个模型行上，同一供应商加第二个
模型还要重复填 Key。现在密钥上移到 providers，model_catalog 只保留模型自己的
参数。

回填规则：每个 (provider, base_url) 组合生成一个供应商，密钥取该组合里
最新一条非空密文，避免丢 Key。
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "providers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("preset", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=True),
        sa.Column("api_key_encrypted", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.execute(
        """
        WITH combos AS (
            SELECT DISTINCT provider, base_url
            FROM model_catalog
        )
        INSERT INTO providers (kind, preset, name, base_url, api_key_encrypted, created_at)
        SELECT
            CASE WHEN c.provider = 'ollama' THEN 'ollama' ELSE 'openai' END,
            c.provider,
            c.provider,
            c.base_url,
            (
                SELECT k.api_key_encrypted
                FROM model_catalog k
                WHERE k.provider = c.provider
                  AND k.base_url IS NOT DISTINCT FROM c.base_url
                  AND k.api_key_encrypted IS NOT NULL
                ORDER BY k.id DESC
                LIMIT 1
            ),
            NOW()
        FROM combos c
        """
    )

    op.add_column("model_catalog", sa.Column("provider_id", sa.Integer(), nullable=True))
    op.execute(
        """
        UPDATE model_catalog m
        SET provider_id = p.id
        FROM providers p
        WHERE p.preset = m.provider
          AND p.base_url IS NOT DISTINCT FROM m.base_url
        """
    )
    op.execute("ALTER TABLE model_catalog ALTER COLUMN provider_id SET NOT NULL")
    op.create_foreign_key(
        "fk_model_catalog_provider",
        "model_catalog",
        "providers",
        ["provider_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_model_catalog_provider_id", "model_catalog", ["provider_id"])

    op.drop_column("model_catalog", "provider")
    op.drop_column("model_catalog", "base_url")
    op.drop_column("model_catalog", "api_key_encrypted")


def downgrade() -> None:
    op.add_column("model_catalog", sa.Column("provider", sa.String(length=50), nullable=True))
    op.add_column("model_catalog", sa.Column("base_url", sa.String(length=500), nullable=True))
    op.add_column("model_catalog", sa.Column("api_key_encrypted", sa.Text(), nullable=True))

    op.execute(
        """
        UPDATE model_catalog m
        SET provider = p.preset,
            base_url = p.base_url,
            api_key_encrypted = p.api_key_encrypted
        FROM providers p
        WHERE p.id = m.provider_id
        """
    )
    op.execute("ALTER TABLE model_catalog ALTER COLUMN provider SET NOT NULL")

    op.drop_index("ix_model_catalog_provider_id", table_name="model_catalog")
    op.drop_constraint("fk_model_catalog_provider", "model_catalog", type_="foreignkey")
    op.drop_column("model_catalog", "provider_id")
    op.drop_table("providers")
