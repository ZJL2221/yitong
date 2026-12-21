"""向量列维度管理。

建表时列是 vector(1024)，只是第一次部署的默认值。开发者选了别的模型时，
首次写入前把列迁移到模型的实际维度，避免「空库也要先手动重建」。
有切片时不做迁移，交给「重建索引」重新向量化。
"""

from sqlalchemy import text

from yitong.db.session import engine

INDEX_NAME = "ix_chunks_embedding"
# 事务级 advisory lock：避免两个上传批次同时 ALTER 同一张表
_LOCK_KEY = 918_273_645


def _column_dim(conn) -> int | None:
    """读取 chunks.embedding 当前的维度；列没有声明维度时返回 None。"""
    spec = conn.execute(
        text(
            "SELECT format_type(a.atttypid, a.atttypmod) "
            "FROM pg_attribute a "
            "WHERE a.attrelid = 'chunks'::regclass "
            "AND a.attname = 'embedding' AND NOT a.attisdropped"
        )
    ).scalar()
    if not spec or not spec.startswith("vector("):
        return None
    return int(spec[len("vector(") : -1])


def ensure_embedding_dim(dim: int) -> None:
    """把向量列调整到 dim，保证第一次上传非 1024 维模型也能直接写入。"""
    if dim <= 0:
        return

    with engine.begin() as conn:
        if conn.dialect.name != "postgresql":
            return
        conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK_KEY})
        if _column_dim(conn) == dim:
            return

        rows = conn.execute(text("SELECT count(*) FROM chunks")).scalar() or 0
        if rows:
            raise RuntimeError("向量维度与已有切片不一致，请先重建索引")

        # 维度变了 HNSW 索引必须重建，否则查询会报维度不匹配
        conn.execute(text(f"DROP INDEX IF EXISTS {INDEX_NAME}"))
        conn.execute(text(f"ALTER TABLE chunks ALTER COLUMN embedding TYPE vector({dim})"))
        conn.execute(
            text(
                f"CREATE INDEX IF NOT EXISTS {INDEX_NAME} "
                "ON chunks USING hnsw (embedding vector_cosine_ops)"
            )
        )
