"""向量与关键词检索：直接使用 PostgreSQL + pgvector。

公网部署往往要多 worker，进程内嵌的向量库会有并发和一致性风险，
统一放进 PostgreSQL 后，删文档和删切片可以一起提交，备份也只需要一份。
"""

import logging

from sqlalchemy import cast, delete, func, insert, literal, select

from yitong.db.models import Chunk
from yitong.db.session import SessionLocal
from yitong.db.types import VectorCast, to_pg_vector
from yitong.rag.bm25 import tokenize

logger = logging.getLogger(__name__)


def _require_postgres(db) -> None:
    """向量检索依赖 pgvector，SQLite 只用于前端联调，这里给出明确提示。"""
    if db.get_bind().dialect.name != "postgresql":
        raise RuntimeError(
            "知识库检索需要 PostgreSQL + pgvector，请把 YITONG_DATABASE_URL 指向 PostgreSQL"
        )


def bigram_text(text: str) -> str:
    """把正文切成 bigram 拼成空格分隔的串，供 to_tsvector 使用。

    PostgreSQL 自带分词不支持中文，这里沿用项目里 BM25 的 2-gram 方案，
    不用额外安装分词扩展。
    """
    return " ".join(tokenize(text))


def replace_document_chunks(
    document_id: int,
    source: str,
    chunks: list[str],
    vectors: list[list[float]],
) -> None:
    """重写某个文档的全部切片；重新上传或重试时调用。"""
    with SessionLocal() as db:
        _require_postgres(db)
        db.execute(delete(Chunk).where(Chunk.document_id == document_id))
        for index, (text, vector) in enumerate(zip(chunks, vectors, strict=True)):
            db.execute(
                insert(Chunk).values(
                    document_id=document_id,
                    chunk_index=index,
                    source=source,
                    content=text,
                    search_text=bigram_text(text),
                    # 显式 cast，避免 psycopg 把字符串按 text 类型发送
                    embedding=cast(literal(to_pg_vector(vector)), VectorCast()),
                )
            )
        db.commit()


def delete_document_chunks(document_id: int) -> None:
    with SessionLocal() as db:
        db.execute(delete(Chunk).where(Chunk.document_id == document_id))
        db.commit()


def vector_search(vector: list[float], limit: int) -> list[dict]:
    """按余弦距离取最相近的切片。"""
    if limit <= 0:
        return []

    distance = Chunk.embedding.op("<=>")(
        cast(literal(to_pg_vector(vector)), VectorCast())
    )
    stmt = (
        select(
            Chunk.id,
            Chunk.document_id,
            Chunk.source,
            Chunk.chunk_index,
            Chunk.content,
            distance.label("distance"),
        )
        .order_by(distance.asc())
        .limit(limit)
    )

    with SessionLocal() as db:
        _require_postgres(db)
        rows = db.execute(stmt).all()

    return [
        {
            "id": row.id,
            "document_id": row.document_id,
            "source": row.source,
            "chunk": row.chunk_index,
            "text": row.content,
            # cosine 距离 0~2，转成 0~1 的相似度便于阅读
            "score": round(1 - float(row.distance), 4),
        }
        for row in rows
    ]


def keyword_search(query: str, limit: int) -> list[dict]:
    """bigram + PostgreSQL 全文检索，取关键词命中的切片。"""
    tokens = tokenize(query)
    if not tokens or limit <= 0:
        return []

    tsquery = func.to_tsquery("simple", " | ".join(tokens))
    tsv = func.to_tsvector("simple", Chunk.search_text)
    rank = func.ts_rank_cd(tsv, tsquery)

    stmt = (
        select(
            Chunk.id,
            Chunk.document_id,
            Chunk.source,
            Chunk.chunk_index,
            Chunk.content,
            rank.label("rank"),
        )
        .where(tsv.op("@@")(tsquery))
        .order_by(rank.desc())
        .limit(limit)
    )

    with SessionLocal() as db:
        _require_postgres(db)
        rows = db.execute(stmt).all()

    return [
        {
            "id": row.id,
            "document_id": row.document_id,
            "source": row.source,
            "chunk": row.chunk_index,
            "text": row.content,
            "score": round(float(row.rank), 4),
        }
        for row in rows
    ]


def chunk_neighbors(document_id: int, indexes: set[int]) -> dict[int, str]:
    """取同一文档里指定序号的切片正文，用于展示前后文。"""
    if not indexes:
        return {}

    with SessionLocal() as db:
        rows = db.execute(
            select(Chunk.chunk_index, Chunk.content).where(
                Chunk.document_id == document_id,
                Chunk.chunk_index.in_(indexes),
            )
        ).all()

    return {row.chunk_index: row.content for row in rows}
