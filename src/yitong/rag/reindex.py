"""重建索引：按当前向量模型与切片参数重新处理全部文档。

换向量模型会改变向量维度，所以这里先清空 chunks、把 embedding 列迁移到新维度，
再逐篇重新提取、切片、向量化。Ollama 与云端接口都走同一套配置。
"""

import logging
import threading
from dataclasses import replace
from datetime import UTC, datetime

from sqlalchemy import func, select, text, update

from yitong.db.models import Document, RagSettings, RetrievalModel
from yitong.db.session import SessionLocal, engine
from yitong.rag.embed import probe_dimension
from yitong.rag.pipeline import process_batch
from yitong.rag.settings import compute_signature, read_row, read_runtime

logger = logging.getLogger(__name__)

# 单进程内只允许一个重建任务；多 worker 上线后再换成数据库 advisory lock
_lock = threading.Lock()

MAX_DIM = 2000


def reset_stale_reindex() -> None:
    """服务重启后，把上次没跑完的状态标成失败，提示管理员重来。"""
    with SessionLocal() as db:
        row = db.get(RagSettings, 1)
        if row is None or row.reindex_status != "running":
            return
        row.reindex_status = "failed"
        row.reindex_error = "服务重启导致索引重建中断，请重新执行"
        row.reindex_finished_at = datetime.now(UTC)
        db.commit()


def _set_status(**fields) -> None:
    with SessionLocal() as db:
        row = db.get(RagSettings, 1)
        if row is None:
            row = RagSettings(id=1)
            db.add(row)
        for key, value in fields.items():
            setattr(row, key, value)
        db.commit()


def _migrate_embedding_column(dim: int) -> None:
    """清空切片并把向量列迁移到新维度，同时重建 HNSW 索引。"""
    with engine.begin() as conn:
        if conn.dialect.name != "postgresql":
            raise RuntimeError("重建索引需要 PostgreSQL + pgvector")
        conn.execute(text("DROP INDEX IF EXISTS ix_chunks_embedding"))
        conn.execute(text("TRUNCATE TABLE chunks RESTART IDENTITY"))
        conn.execute(
            text(f"ALTER TABLE chunks ALTER COLUMN embedding TYPE vector({dim})")
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_chunks_embedding "
                "ON chunks USING hnsw (embedding vector_cosine_ops)"
            )
        )


def _remember_dim(dim: int) -> None:
    """模型实际返回的维度与保存值不同时，以后者为准并写入预设。"""
    with SessionLocal() as db:
        row = db.get(RagSettings, 1)
        if row is None or not row.embedding_model_id:
            return
        model = db.get(RetrievalModel, row.embedding_model_id)
        if model is not None and model.dim != dim:
            model.dim = dim
            db.commit()


def _rebuild() -> None:
    started = datetime.now(UTC)
    _set_status(
        reindex_status="running",
        reindex_error=None,
        reindex_started_at=started,
        reindex_finished_at=None,
    )

    with SessionLocal() as db:
        row = read_row(db)
        runtime = read_runtime(db)
        config = runtime.embedding
        chunk_size = runtime.chunk_size
        chunk_overlap = runtime.chunk_overlap
        doc_ids = list(
            db.scalars(select(Document.id).where(Document.deleted_at.is_(None))).all()
        )

    dim = probe_dimension(config)
    if not 1 <= dim <= MAX_DIM:
        raise ValueError(f"向量维度 {dim} 超出范围，最多支持 {MAX_DIM} 维")

    _remember_dim(dim)
    _migrate_embedding_column(dim)

    # 旧配置回退时用 index_dim 作为向量维度，先更新，避免逐篇处理时校验失败
    with SessionLocal() as db:
        row = db.get(RagSettings, 1)
        if row is not None:
            row.index_dim = dim
            db.commit()

    with SessionLocal() as db:
        db.execute(
            update(Document)
            .where(Document.deleted_at.is_(None))
            .values(status="pending", error=None, chunk_count=0)
        )
        db.commit()

    process_batch(doc_ids, allow_reindex=True)

    with SessionLocal() as db:
        failed = (
            db.scalar(
                select(func.count())
                .select_from(Document)
                .where(Document.deleted_at.is_(None), Document.status == "failed")
            )
            or 0
        )
        total = (
            db.scalar(
                select(func.count())
                .select_from(Document)
                .where(Document.deleted_at.is_(None))
            )
            or 0
        )
        row = db.get(RagSettings, 1)
        if row is None:
            row = RagSettings(id=1)
            db.add(row)

        row.index_dim = dim
        row.index_signature = compute_signature(
            replace(config, dim=dim), chunk_size, chunk_overlap
        )
        row.indexed_at = datetime.now(UTC)
        row.reindex_status = "partial" if failed else "done"
        row.reindex_error = (
            f"{failed} / {total} 个文档失败，请在文档列表查看原因" if failed else None
        )
        row.reindex_finished_at = datetime.now(UTC)
        db.commit()

    logger.info("索引重建完成：%s 个文档，%s 维", total, dim)


def _run() -> None:
    try:
        _rebuild()
    except Exception as exc:
        logger.exception("索引重建失败：%s", exc)
        _set_status(
            reindex_status="failed",
            reindex_error=str(exc)[:500],
            reindex_finished_at=datetime.now(UTC),
        )
    finally:
        _lock.release()


def start_rebuild() -> bool:
    """启动后台重建；已有任务在跑时返回 False。"""
    if not _lock.acquire(blocking=False):
        return False
    try:
        _set_status(
            reindex_status="running",
            reindex_error=None,
            reindex_started_at=datetime.now(UTC),
            reindex_finished_at=None,
        )
        threading.Thread(target=_run, daemon=True).start()
        return True
    except Exception:
        _lock.release()
        raise
