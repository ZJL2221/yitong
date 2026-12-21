"""管理员模型目录：供应商、模型、连通性测试与上游发现。

密钥归属在供应商（providers）上，模型只引用 provider_id：
同一供应商加第二个模型不用重复填 Key，换 Key 也只改一处。
"""

from typing import Annotated, Literal
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from yitong.audit import write_audit
from yitong.config import settings
from yitong.db.models import ModelCatalog, ModelProvider, User
from yitong.db.session import get_db
from yitong.provider.factory import create_chat_model
from yitong.provider.schema import ModelConfig
from yitong.security.crypto import decrypt_secret, encrypt_secret, mask_secret
from yitong.security.dependencies import require_admin

router = APIRouter(prefix="/admin/models", tags=["admin"])

DISCOVER_TIMEOUT = 8.0
# 云厂商元数据地址，避免管理员误填后被用来探测内网凭据
BLOCKED_HOSTS = {"169.254.169.254", "metadata.google.internal"}


class ModelCreate(BaseModel):
    model_name: str = Field(..., max_length=200)
    # 已有供应商：只传 provider_id，密钥沿用
    provider_id: int | None = None
    # 新供应商：预设标识 + 端点 + 密钥
    provider: str = Field(default="custom", max_length=50)
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=500)
    temperature: float | None = Field(default=None, ge=0, le=2)
    is_default: bool = False
    # 每个模型单独记录深度思考能力；不支持的模型打开也不会生效
    thinking_enabled: bool = False
    thinking_effort: Literal["high", "max"] = "high"


class ModelUpdate(BaseModel):
    model_name: str | None = Field(default=None, max_length=200)
    temperature: float | None = Field(default=None, ge=0, le=2)
    is_default: bool | None = None
    thinking_enabled: bool | None = None
    thinking_effort: Literal["high", "max"] | None = None


class ModelOut(BaseModel):
    id: int
    provider_id: int
    # 预设标识，前端用来选图标和文案：openai / deepseek / ollama / custom
    provider: str
    provider_name: str
    base_url: str | None
    api_key_masked: str | None
    model_name: str
    temperature: float | None
    is_default: bool
    thinking_enabled: bool
    thinking_effort: str


class TestRequest(BaseModel):
    """连通性测试：可以传表单原值，也可以只传已保存的 provider_id。"""

    provider: str = Field(default="custom", max_length=50)
    model_name: str = Field(..., max_length=200)
    provider_id: int | None = None
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=500)


class DiscoverRequest(BaseModel):
    """从上游拉取可调用模型列表。"""

    provider: str = Field(default="custom", max_length=50)
    provider_id: int | None = None
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=500)


def _normalize_base(url: str | None) -> str | None:
    if not url:
        return None
    return url.strip().rstrip("/")


def _kind_for(provider: str) -> str:
    return "ollama" if provider == "ollama" else "openai"


def _to_out(entry: ModelCatalog) -> ModelOut:
    provider = entry.provider_row
    plain = (
        decrypt_secret(provider.api_key_encrypted) if provider.api_key_encrypted else None
    )
    return ModelOut(
        id=entry.id,
        provider_id=provider.id,
        provider=provider.preset,
        provider_name=provider.name,
        base_url=provider.base_url,
        api_key_masked=mask_secret(plain),
        model_name=entry.model_name,
        temperature=entry.temperature,
        is_default=entry.is_default,
        thinking_enabled=bool(entry.thinking_enabled),
        thinking_effort=entry.thinking_effort,
    )


def _clear_default(db: Session, keep_id: int | None = None) -> None:
    """全局只能有一个默认模型。"""
    for entry in db.scalars(select(ModelCatalog).where(ModelCatalog.is_default.is_(True))).all():
        if entry.id != keep_id:
            entry.is_default = False


def _find_provider(db: Session, kind: str, base_url: str | None) -> ModelProvider | None:
    stmt = select(ModelProvider).where(ModelProvider.kind == kind)
    if base_url is None:
        stmt = stmt.where(ModelProvider.base_url.is_(None))
    else:
        stmt = stmt.where(ModelProvider.base_url == base_url)
    return db.scalar(stmt)


def _resolve_provider(db: Session, payload: ModelCreate) -> ModelProvider:
    """拿到供应商：已有就复用（可选更新密钥），没有就新建。"""
    if payload.provider_id is not None:
        provider = db.get(ModelProvider, payload.provider_id)
        if provider is None:
            raise HTTPException(status_code=404, detail="供应商不存在")
        if payload.api_key:
            provider.api_key_encrypted = encrypt_secret(payload.api_key)
        return provider

    kind = _kind_for(payload.provider)
    base_url = _normalize_base(payload.base_url)
    # 内置预设的地址可以留空（走默认端点），自定义供应商必须填
    if payload.provider == "custom" and kind == "openai" and not base_url:
        raise HTTPException(status_code=400, detail="Base URL 不能为空")

    existing = _find_provider(db, kind, base_url)
    if existing is not None:
        if payload.api_key:
            existing.api_key_encrypted = encrypt_secret(payload.api_key)
        return existing

    if kind == "openai" and not payload.api_key:
        raise HTTPException(status_code=400, detail="API 密钥不能为空")

    provider = ModelProvider(
        kind=kind,
        preset=payload.provider,
        name=payload.provider,
        base_url=base_url,
        api_key_encrypted=encrypt_secret(payload.api_key) if payload.api_key else None,
    )
    db.add(provider)
    db.flush()
    return provider


def _safe_base_url(raw: str | None, fallback: str | None) -> str:
    """校验并规范化上游地址：只允许 http/https，挡掉云元数据地址。

    不封内网地址：Ollama 和自建网关经常就跑在本机或局域网里。
    """
    url = _normalize_base(raw) or _normalize_base(fallback)
    if not url:
        raise HTTPException(status_code=400, detail="Base URL 不能为空")

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Base URL 必须是 http/https 地址")
    if (parsed.hostname or "").lower() in BLOCKED_HOSTS:
        raise HTTPException(status_code=400, detail="不允许访问该地址")
    return url


def _openai_headers(api_key: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


def _upstream_models(kind: str, base_url: str, api_key: str | None) -> list[str]:
    """请求上游的模型列表，统一返回模型 ID 数组。"""
    if kind == "ollama":
        url = f"{base_url}/api/tags"
        headers: dict[str, str] = {}
    else:
        url = f"{base_url}/models"
        headers = _openai_headers(api_key)

    try:
        response = httpx.get(url, headers=headers, timeout=DISCOVER_TIMEOUT, follow_redirects=False)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=400, detail=f"无法连接上游：{exc}") from exc

    if response.status_code in (401, 403):
        raise HTTPException(status_code=400, detail="上游拒绝访问，请检查 API 密钥")
    if response.status_code == 404:
        raise HTTPException(status_code=400, detail="上游没有模型列表接口，请检查 Base URL")
    if response.status_code >= 400:
        raise HTTPException(status_code=400, detail=f"上游返回 {response.status_code}")

    try:
        data = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="上游返回的不是 JSON") from exc

    items = data.get("data") if isinstance(data, dict) else data
    if not isinstance(items, list):
        items = data.get("models") if isinstance(data, dict) else []

    names: list[str] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        name = item.get("id") or item.get("name")
        if name:
            names.append(str(name))

    return sorted(set(names))


@router.get("", response_model=list[ModelOut])
def list_models(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ModelOut]:
    entries = db.scalars(select(ModelCatalog).order_by(ModelCatalog.id.asc())).all()
    return [_to_out(e) for e in entries]


@router.post("", response_model=ModelOut, status_code=status.HTTP_201_CREATED)
def create_model(
    payload: ModelCreate,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> ModelOut:
    provider = _resolve_provider(db, payload)

    exists = db.scalar(
        select(ModelCatalog).where(
            ModelCatalog.provider_id == provider.id,
            ModelCatalog.model_name == payload.model_name,
        )
    )
    if exists is not None:
        raise HTTPException(status_code=409, detail="该供应商下已有同名模型")

    entry = ModelCatalog(
        provider_id=provider.id,
        model_name=payload.model_name,
        temperature=payload.temperature,
        is_default=payload.is_default,
        thinking_enabled=payload.thinking_enabled,
        thinking_effort=payload.thinking_effort,
    )
    db.add(entry)
    db.flush()

    if payload.is_default:
        _clear_default(db, keep_id=entry.id)

    write_audit(
        db,
        admin,
        "model.create",
        target_type="model",
        target_id=entry.id,
        detail={
            "model_name": entry.model_name,
            "provider": provider.preset,
            "is_default": entry.is_default,
        },
        request=request,
    )
    db.commit()
    db.refresh(entry)
    return _to_out(entry)


@router.post("/discover")
def discover_models(
    payload: DiscoverRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    """从上游拉模型列表；已保存的供应商直接用库里的密钥。"""
    provider: ModelProvider | None = None
    if payload.provider_id is not None:
        provider = db.get(ModelProvider, payload.provider_id)
        if provider is None:
            raise HTTPException(status_code=404, detail="供应商不存在")

    if provider is not None:
        kind = provider.kind
        # 只有 Ollama 才回退到环境变量里的默认地址，云端端点必须显式保存
        base_url = _safe_base_url(
            provider.base_url,
            settings.ollama_base_url if kind == "ollama" else None,
        )
        api_key = payload.api_key or (
            decrypt_secret(provider.api_key_encrypted) if provider.api_key_encrypted else None
        )
    else:
        kind = _kind_for(payload.provider)
        base_url = _safe_base_url(
            payload.base_url,
            settings.ollama_base_url if kind == "ollama" else None,
        )
        api_key = payload.api_key

    if kind == "openai" and not api_key:
        raise HTTPException(status_code=400, detail="请先填写 API 密钥")

    models = _upstream_models(kind, base_url, api_key)
    return {"models": models, "count": len(models)}


@router.post("/test")
def test_connection(
    payload: TestRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """用表单参数或已保存的供应商配置真实调用一次模型。

    注意：会消耗少量 token。响应里不返回模型输出，只返回成功/失败。
    """
    provider: ModelProvider | None = None
    if payload.provider_id is not None:
        provider = db.get(ModelProvider, payload.provider_id)
        if provider is None:
            raise HTTPException(status_code=404, detail="供应商不存在")

    if provider is not None:
        kind = provider.kind
        base_url = provider.base_url
        api_key = payload.api_key or (
            decrypt_secret(provider.api_key_encrypted) if provider.api_key_encrypted else None
        )
        preset = provider.preset
    else:
        kind = _kind_for(payload.provider)
        base_url = _normalize_base(payload.base_url)
        api_key = payload.api_key
        preset = payload.provider

    if kind == "openai" and not api_key:
        raise HTTPException(status_code=400, detail="请先填写 API 密钥")

    try:
        model = create_chat_model(
            ModelConfig(
                provider=preset,
                model=payload.model_name,
                base_url=base_url,
                api_key=api_key,
            )
        )
        model.invoke("ping")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"连接失败：{exc}") from exc

    return {"status": "ok", "message": "连接成功"}


@router.patch("/{model_id}", response_model=ModelOut)
def update_model(
    model_id: int,
    payload: ModelUpdate,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> ModelOut:
    entry = db.get(ModelCatalog, model_id)
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="模型不存在")

    changes = payload.model_dump(exclude_none=True)
    if payload.model_name is not None:
        entry.model_name = payload.model_name
    if payload.temperature is not None:
        entry.temperature = payload.temperature
    if payload.thinking_enabled is not None:
        entry.thinking_enabled = payload.thinking_enabled
    if payload.thinking_effort is not None:
        entry.thinking_effort = payload.thinking_effort
    if payload.is_default is not None:
        entry.is_default = payload.is_default
        if payload.is_default:
            _clear_default(db, keep_id=entry.id)

    if changes:
        write_audit(
            db,
            admin,
            "model.update",
            target_type="model",
            target_id=entry.id,
            detail=changes,
            request=request,
        )
    db.commit()
    db.refresh(entry)
    return _to_out(entry)


@router.delete("/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_model(
    model_id: int,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    entry = db.get(ModelCatalog, model_id)
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="模型不存在")
    write_audit(
        db,
        admin,
        "model.delete",
        target_type="model",
        target_id=entry.id,
        detail={"model_name": entry.model_name},
        request=request,
    )
    # 供应商行保留：密钥下次添加同端点模型时还能复用
    db.delete(entry)
    db.commit()


@router.delete("/providers/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_provider(
    provider_id: int,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """删除供应商及其全部模型；如果里面是当前使用模型，聊天会回到未配置状态。"""
    provider = db.get(ModelProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="供应商不存在")
    write_audit(
        db,
        admin,
        "provider.delete",
        target_type="provider",
        target_id=provider.id,
        detail={"name": provider.name, "base_url": provider.base_url},
        request=request,
    )
    db.delete(provider)
    db.commit()


@router.post("/sync-ollama", response_model=list[ModelOut])
def sync_ollama(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ModelOut]:
    """把本机 Ollama 已安装的模型补进目录，已存在的不重复。"""
    try:
        response = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=5.0)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="无法连接 Ollama") from exc

    provider = _find_provider(db, "ollama", None)
    if provider is None:
        provider = ModelProvider(kind="ollama", preset="ollama", name="ollama")
        db.add(provider)
        db.flush()

    existing = {e.model_name for e in provider.models}
    for item in response.json().get("models", []):
        name = item["name"]
        if name in existing:
            continue
        db.add(ModelCatalog(provider_id=provider.id, model_name=name))

    db.commit()
    return [
        _to_out(e)
        for e in db.scalars(select(ModelCatalog).order_by(ModelCatalog.id.asc())).all()
    ]
