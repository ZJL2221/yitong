"""文档检索设置：全局单行，仅管理员可改。"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from yitong.audit import write_audit
from yitong.db.models import Chunk, RagSettings, RetrievalModel, User
from yitong.db.session import get_db
from yitong.rag.settings import read_row, read_runtime
from yitong.security.dependencies import require_admin

router = APIRouter(prefix="/admin/rag-settings", tags=["admin"])

SETTINGS_ID = 1


class RagSettingsOut(BaseModel):
    enabled: bool
    embedding_model_id: int | None
    embedding_model: str
    embedding_provider: str
    embedding_base_url: str | None
    embedding_dim: int | None
    rerank_model_id: int | None
    rerank_model: str
    rerank_provider: str
    rerank_base_url: str | None
    hybrid_search: bool
    top_k: int
    rerank_top_n: int
    chunk_size: int
    chunk_overlap: int
    index_signature: str | None
    index_dim: int | None
    indexed_at: datetime | None
    # 索引里实际有多少切片；为 0 才是真的“尚未建立”
    chunk_count: int
    # 当前配置与已建索引不一致时，前端提示去「文档」重建
    needs_reindex: bool
    reindex_status: str
    reindex_error: str | None


class RagSettingsUpdate(BaseModel):
    enabled: bool | None = None
    # 从已添加的检索模型里选择；显式传 null 表示清空重排
    embedding_model_id: int | None = None
    rerank_model_id: int | None = None
    # 旧字段保留：直接改模型名 / 地址时自动回退到旧逻辑
    embedding_model: str | None = Field(default=None, max_length=100)
    rerank_model: str | None = Field(default=None, max_length=100)
    rerank_base_url: str | None = Field(default=None, max_length=500)
    hybrid_search: bool | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)
    rerank_top_n: int | None = Field(default=None, ge=1, le=50)
    chunk_size: int | None = Field(default=None, ge=100, le=4000)
    chunk_overlap: int | None = Field(default=None, ge=0, le=2000)


def _to_out(db: Session, row: RagSettings) -> RagSettingsOut:
    runtime = read_runtime(db)
    chunk_count = int(db.scalar(select(func.count()).select_from(Chunk)) or 0)
    return RagSettingsOut(
        enabled=runtime.enabled,
        embedding_model_id=row.embedding_model_id,
        embedding_model=runtime.embedding.model,
        embedding_provider=runtime.embedding.provider,
        embedding_base_url=runtime.embedding.base_url,
        embedding_dim=runtime.embedding.dim,
        rerank_model_id=row.rerank_model_id,
        rerank_model=runtime.rerank.model if runtime.rerank else "",
        rerank_provider=runtime.rerank.provider if runtime.rerank else "openai",
        rerank_base_url=runtime.rerank.base_url if runtime.rerank else None,
        hybrid_search=bool(row.hybrid_search),
        top_k=row.top_k or 5,
        rerank_top_n=row.rerank_top_n or 15,
        chunk_size=runtime.chunk_size,
        chunk_overlap=runtime.chunk_overlap,
        index_signature=runtime.index_signature,
        index_dim=runtime.index_dim,
        indexed_at=row.indexed_at,
        chunk_count=chunk_count,
        needs_reindex=runtime.needs_reindex,
        reindex_status=row.reindex_status or "idle",
        reindex_error=row.reindex_error,
    )


def _pick_model(db: Session, model_id: int, kind: str) -> RetrievalModel:
    model = db.get(RetrievalModel, model_id)
    if model is None or model.kind != kind:
        raise HTTPException(status_code=400, detail="检索模型不存在")
    return model


@router.get("", response_model=RagSettingsOut)
def get_settings(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> RagSettingsOut:
    return _to_out(db, read_row(db))


@router.put("", response_model=RagSettingsOut)
def update_settings(
    payload: RagSettingsUpdate,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> RagSettingsOut:
    row = db.get(RagSettings, SETTINGS_ID)
    if row is None:
        row = RagSettings(id=SETTINGS_ID)
        db.add(row)

    if payload.enabled is not None:
        row.enabled = payload.enabled

    if "embedding_model_id" in payload.model_fields_set:
        if payload.embedding_model_id is None:
            raise HTTPException(status_code=400, detail="请选择向量模型")
        model = _pick_model(db, payload.embedding_model_id, "embedding")
        row.embedding_model_id = model.id
        row.embedding_model = model.name

    if "rerank_model_id" in payload.model_fields_set:
        if payload.rerank_model_id is None:
            row.rerank_model_id = None
            row.rerank_model = ""
            row.rerank_base_url = None
        else:
            model = _pick_model(db, payload.rerank_model_id, "rerank")
            row.rerank_model_id = model.id
            row.rerank_model = model.name
            row.rerank_base_url = model.base_url

    # 旧字段直接修改时，清掉模型引用，避免两者打架
    if payload.embedding_model is not None:
        row.embedding_model = payload.embedding_model
        row.embedding_model_id = None
    if payload.rerank_model is not None:
        row.rerank_model = payload.rerank_model
        row.rerank_model_id = None
    if "rerank_base_url" in payload.model_fields_set:
        row.rerank_base_url = payload.rerank_base_url or None
        row.rerank_model_id = None

    if payload.chunk_size is not None:
        row.chunk_size = payload.chunk_size
    if payload.chunk_overlap is not None:
        row.chunk_overlap = payload.chunk_overlap
    if payload.hybrid_search is not None:
        row.hybrid_search = payload.hybrid_search
    if payload.top_k is not None:
        row.top_k = payload.top_k
    if payload.rerank_top_n is not None:
        row.rerank_top_n = payload.rerank_top_n

    effective_size = row.chunk_size or 600
    effective_overlap = row.chunk_overlap if row.chunk_overlap is not None else 80
    if effective_overlap >= effective_size:
        raise HTTPException(status_code=400, detail="块重叠必须小于块大小")

    write_audit(
        db,
        admin,
        "rag.update",
        target_type="settings",
        detail=payload.model_dump(exclude_none=True),
        request=request,
    )
    db.commit()
    db.refresh(row)
    return _to_out(db, row)
