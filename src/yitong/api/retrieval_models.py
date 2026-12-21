"""检索模型预设：向量模型与重排模型的增删查，以及保存前的连通性测试。"""

from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from yitong.audit import write_audit
from yitong.config import settings
from yitong.db.models import RagSettings, RetrievalModel, User
from yitong.db.session import get_db
from yitong.rag.embed import probe_dimension
from yitong.rag.rerank import rerank_scores
from yitong.rag.settings import EmbeddingConfig, RerankConfig
from yitong.security.crypto import encrypt_secret
from yitong.security.dependencies import require_admin

router = APIRouter(prefix="/admin/retrieval-models", tags=["admin"])

# 与模型供应商一致：不允许访问云元数据地址，内网地址保留给 Ollama / 自建服务
BLOCKED_HOSTS = {"169.254.169.254", "metadata.google.internal"}


class RetrievalModelIn(BaseModel):
    kind: Literal["embedding", "rerank"]
    name: str = Field(min_length=1, max_length=200)
    # ollama 只有向量接口；llamacpp 用于本地 / 自建的 /v1/rerank 服务
    provider: Literal["ollama", "openai", "llamacpp"] = "ollama"
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=500)
    dim: int | None = Field(default=None, ge=1, le=2000)


class RetrievalModelOut(BaseModel):
    id: int
    kind: str
    name: str
    provider: str
    base_url: str | None
    dim: int | None
    has_key: bool
    created_at: datetime


class TestOut(BaseModel):
    ok: bool
    dim: int | None = None
    message: str


def _to_out(model: RetrievalModel) -> RetrievalModelOut:
    return RetrievalModelOut(
        id=model.id,
        kind=model.kind,
        name=model.name,
        provider=model.provider,
        base_url=model.base_url,
        dim=model.dim,
        has_key=bool(model.api_key_encrypted),
        created_at=model.created_at,
    )


def _verify_url(provider: str, raw: str | None) -> str | None:
    value = (raw or "").strip()
    if not value:
        if provider == "ollama":
            return None
        raise HTTPException(status_code=400, detail="请填写 Base URL")
    if not value.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Base URL 必须是 http/https 地址")
    parsed = urlparse(value)
    if not parsed.netloc:
        raise HTTPException(status_code=400, detail="Base URL 格式不正确")
    if (parsed.hostname or "").lower() in BLOCKED_HOSTS:
        raise HTTPException(status_code=400, detail="不允许访问该地址")
    return value.rstrip("/")


def _embedding_config(payload: RetrievalModelIn) -> EmbeddingConfig:
    base = _verify_url(payload.provider, payload.base_url)
    if payload.provider == "ollama" and not base:
        base = settings.ollama_base_url
    return EmbeddingConfig(
        provider=payload.provider,
        model=payload.name.strip(),
        base_url=base,
        api_key=(payload.api_key or "").strip() or None,
        dim=payload.dim,
    )


def _rerank_config(payload: RetrievalModelIn) -> RerankConfig:
    base = _verify_url(payload.provider, payload.base_url)
    if not base:
        raise HTTPException(status_code=400, detail="请填写重排服务地址")
    return RerankConfig(
        provider=payload.provider,
        model=payload.name.strip(),
        base_url=base,
        api_key=(payload.api_key or "").strip() or None,
    )


def _probe(payload: RetrievalModelIn) -> int | None:
    """真连一次：向量模型返回维度，重排模型确认能拿到评分。"""
    if payload.kind == "embedding":
        try:
            return probe_dimension(_embedding_config(payload))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        scores = rerank_scores("测试查询", ["第一段候选", "第二段候选"], _rerank_config(payload))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not scores:
        raise HTTPException(status_code=400, detail="重排服务没有返回结果，请检查模型名")
    return None


@router.get("", response_model=list[RetrievalModelOut])
def list_models(
    kind: Literal["embedding", "rerank"],
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[RetrievalModelOut]:
    rows = db.scalars(
        select(RetrievalModel)
        .where(RetrievalModel.kind == kind)
        .order_by(RetrievalModel.created_at.desc(), RetrievalModel.id.desc())
    ).all()
    return [_to_out(row) for row in rows]


@router.post("/test", response_model=TestOut)
def test_model(
    payload: RetrievalModelIn,
    admin: Annotated[User, Depends(require_admin)],
) -> TestOut:
    dim = _probe(payload)
    if payload.kind == "embedding":
        return TestOut(ok=True, dim=dim, message=f"连接成功，向量维度 {dim}")
    return TestOut(ok=True, message="连接成功，重排服务返回了评分")


@router.post("", response_model=RetrievalModelOut)
def create_model(
    payload: RetrievalModelIn,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> RetrievalModelOut:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="模型 ID 不能为空")

    # 探测一次只为确认能连上；返回的维度不落库，留空就交给模型自己决定
    _probe(payload)
    key = (payload.api_key or "").strip()
    model = RetrievalModel(
        kind=payload.kind,
        name=name,
        provider=payload.provider,
        base_url=_verify_url(payload.provider, payload.base_url),
        api_key_encrypted=encrypt_secret(key) if key else None,
        dim=payload.dim,
    )
    db.add(model)
    db.flush()

    write_audit(
        db,
        admin,
        "retrieval_model.create",
        target_type="retrieval_model",
        target_id=model.id,
        detail={"kind": payload.kind, "name": name, "provider": payload.provider},
        request=request,
    )
    db.commit()
    db.refresh(model)
    return _to_out(model)


@router.put("/{model_id}", response_model=RetrievalModelOut)
def update_model(
    model_id: int,
    payload: RetrievalModelIn,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> RetrievalModelOut:
    model = db.get(RetrievalModel, model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="检索模型不存在")
    if payload.kind != model.kind:
        raise HTTPException(status_code=400, detail="模型类型不能修改")

    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="模型 ID 不能为空")

    # 同样只验证连通性；空的维度保持为空，不把探测结果写死进配置
    _probe(payload)
    model.name = name
    model.provider = payload.provider
    model.base_url = _verify_url(payload.provider, payload.base_url)
    model.dim = payload.dim
    # 留空表示沿用原来的 Key，避免编辑其他字段时把密钥清掉
    key = (payload.api_key or "").strip()
    if key:
        model.api_key_encrypted = encrypt_secret(key)

    write_audit(
        db,
        admin,
        "retrieval_model.update",
        target_type="retrieval_model",
        target_id=model.id,
        detail={"kind": model.kind, "name": name, "provider": payload.provider},
        request=request,
    )
    db.commit()
    db.refresh(model)
    return _to_out(model)


@router.delete("/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_model(
    model_id: int,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    model = db.get(RetrievalModel, model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="检索模型不存在")

    in_use = db.scalar(
        select(RagSettings).where(
            or_(
                RagSettings.embedding_model_id == model_id,
                RagSettings.rerank_model_id == model_id,
            )
        )
    )
    if in_use is not None:
        raise HTTPException(status_code=400, detail="该模型正在使用，请先在检索设置里切换")

    write_audit(
        db,
        admin,
        "retrieval_model.delete",
        target_type="retrieval_model",
        target_id=model.id,
        detail={"kind": model.kind, "name": model.name},
        request=request,
    )
    db.delete(model)
    db.commit()
