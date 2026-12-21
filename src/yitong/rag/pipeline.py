"""上传文档的处理流水线：提取 → 切片 → 向量化 → 写入 pgvector。

后台任务里跑，不用请求的数据库会话，所以自己开 SessionLocal。
"""

import logging
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from yitong.db.models import Attachment, Document, RagSettings
from yitong.db.session import SessionLocal
from yitong.rag.embed import embed_texts
from yitong.rag.extract import extract_text
from yitong.rag.schema import ensure_embedding_dim
from yitong.rag.settings import RetrievalRuntime, compute_signature, read_runtime
from yitong.rag.splitter import split_text
from yitong.rag.store import replace_document_chunks

logger = logging.getLogger(__name__)


def record_index_baseline(row: RagSettings, runtime: RetrievalRuntime, actual_dim: int) -> None:
    """第一次建索引时记下签名与维度。

    模型维度留空（自动探测）时，签名必须用真实返回的维度：
    read_runtime 会用 index_dim 反算签名，写 0 会让第二篇文档起被误判成
    「配置已修改，需要重建索引」，整批上传只有第一篇能成功。
    """
    if row.index_signature is not None:
        return

    dim = runtime.embedding.dim or actual_dim
    row.index_signature = compute_signature(
        replace(runtime.embedding, dim=dim),
        runtime.chunk_size,
        runtime.chunk_overlap,
    )
    row.index_dim = dim


def process_document(doc_id: int, allow_reindex: bool = False) -> None:
    """处理单个文档；任何异常都落到 failed 状态，方便前端单独重试。"""
    with SessionLocal() as db:
        doc = db.get(Document, doc_id)
        if doc is None or doc.deleted_at is not None:
            return

        runtime = read_runtime(db)
        if runtime.needs_reindex and not allow_reindex:
            doc.status = "failed"
            doc.error = "检索配置已修改，请先重建索引后再处理文档"
            db.commit()
            return

        doc.status = "processing"
        doc.error = None
        db.commit()

        try:
            data = Path(doc.stored_path).read_bytes()
            text = extract_text(doc.filename, data)
            chunks = split_text(text, runtime.chunk_size, runtime.chunk_overlap)
            if not chunks:
                raise ValueError("文件里没有可切分的文字")

            vectors = embed_texts(chunks, runtime.embedding)
            # 空库首次使用非 1024 维模型时，先把向量列调整到实际维度
            ensure_embedding_dim(len(vectors[0]))
            # 切片和向量一起写进 PostgreSQL；重传时会先清掉旧切片
            replace_document_chunks(doc.id, doc.rel_path, chunks, vectors)

            doc.status = "done"
            doc.chunk_count = len(chunks)

            # 第一次建库时把签名写下来，之后改模型/切片参数才能判断出需要重建
            if not allow_reindex:
                row = db.get(RagSettings, 1)
                if row is None:
                    row = RagSettings(id=1)
                    db.add(row)
                record_index_baseline(row, runtime, len(vectors[0]))
                # 每成功一篇都刷新时间：之前只在首次建索引时写，
                # 用迁移预置了签名的库就永远不会更新，面板一直显示“尚未建立”
                row.indexed_at = datetime.now(UTC)
        except Exception as exc:
            logger.warning("文档 %s 处理失败：%s", doc.filename, exc)
            doc.status = "failed"
            doc.error = str(exc)[:500]

        db.commit()


def process_batch(doc_ids: list[int], allow_reindex: bool = False) -> None:
    """按顺序处理一批文件；重建索引时允许暂时与旧签名不一致。"""
    for doc_id in doc_ids:
        process_document(doc_id, allow_reindex=allow_reindex)


def resume_unfinished() -> list[int]:
    """应用重启时把中断的文件重置为 pending，返回需要重新处理的 id。

    已经完成的文件不受影响，相当于从失败的那个文件继续。
    """
    with SessionLocal() as db:
        docs = db.scalars(
            select(Document).where(
                Document.deleted_at.is_(None),
                Document.status.in_(("pending", "processing")),
            )
        ).all()
        ids = [doc.id for doc in docs]
        for doc in docs:
            doc.status = "pending"
        if ids:
            db.commit()
        return ids


def process_attachment(attachment_id: int) -> None:
    """把附件解析成纯文本存到磁盘。

    附件属于用户输入：回答时直接读文本拼进消息，不做向量检索，
    所以这里不需要 embedding，处理很快。
    """
    with SessionLocal() as db:
        att = db.get(Attachment, attachment_id)
        if att is None:
            return

        att.status = "processing"
        att.error = None
        db.commit()

        try:
            data = Path(att.stored_path).read_bytes()
            text = extract_text(att.filename, data).strip()
            if not text:
                raise ValueError("文件里没有可用的文字")

            target = Path(att.stored_path).with_suffix(".text.txt")
            target.write_text(text, encoding="utf-8")
            att.text_path = str(target)
            att.status = "done"
        except Exception as exc:
            logger.warning("附件 %s 处理失败：%s", att.filename, exc)
            att.status = "failed"
            att.error = str(exc)[:500]

        db.commit()
