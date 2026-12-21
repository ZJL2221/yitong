"""模型目录接口：Ollama 已安装列表 + 聊天框可切换的模型。"""

from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from yitong.config import settings
from yitong.db.models import ModelCatalog, ModelProvider, User, UserSettings
from yitong.db.session import get_db
from yitong.security.dependencies import get_current_user

router = APIRouter(tags=["models"])


class ModelListResponse(BaseModel):
    provider: str
    models: list[str]
    # 后端当前实际使用的地址，前端用来提示「留空会连哪里」
    base_url: str | None = None


class AvailableModel(BaseModel):
    id: int
    model_name: str
    # 预设标识，前端用来分组和显示供应商名
    provider: str
    provider_name: str
    # 每个模型自己的思考设置，管理员在模型选择器里快速调整
    thinking_enabled: bool
    thinking_effort: str


class AvailableModelsResponse(BaseModel):
    models: list[AvailableModel]
    # 当前生效的模型：个人选择优先，其次全局默认
    current_id: int | None = None


@router.get("/models", response_model=ModelListResponse)
def list_models() -> ModelListResponse:
    """读取 Ollama 的 /api/tags，返回已安装模型名。"""
    url = f"{settings.ollama_base_url}/api/tags"
    try:
        response = httpx.get(url, timeout=5.0)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="无法连接 Ollama，请确认服务已启动。") from exc

    data = response.json()
    models = [item["name"] for item in data.get("models", [])]
    return ModelListResponse(
        provider="ollama",
        models=models,
        base_url=settings.ollama_base_url,
    )


DISCOVER_NON_CHAT_HINTS = ("embed", "rerank", "bge-m3")


def _is_chat_model(name: str) -> bool:
    """过滤掉向量化、重排模型；它们不能对话，不该出现在切换列表里。"""
    lowered = name.lower()
    return not any(hint in lowered for hint in DISCOVER_NON_CHAT_HINTS)


@router.get("/models/available", response_model=AvailableModelsResponse)
def available_models(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AvailableModelsResponse:
    """聊天框的模型切换列表：只返回启用中的对话模型，不含密钥等信息。"""
    rows = [
        (entry, provider)
        for entry, provider in db.execute(
            select(ModelCatalog, ModelProvider)
            .join(ModelProvider, ModelProvider.id == ModelCatalog.provider_id)
            .order_by(ModelProvider.preset.asc(), ModelCatalog.model_name.asc())
        ).all()
        if _is_chat_model(entry.model_name)
    ]

    available_ids = {entry.id for entry, _ in rows}
    current_id = None
    # 只有管理员能切换模型；普通用户始终使用全局默认
    if current_user.role == "admin":
        preference = db.get(UserSettings, current_user.id)
        preferred = preference.model_id if preference is not None else None
        current_id = preferred if preferred in available_ids else None
    if current_id is None:
        current_id = next((entry.id for entry, _ in rows if entry.is_default), None)

    return AvailableModelsResponse(
        models=[
            AvailableModel(
                id=entry.id,
                model_name=entry.model_name,
                provider=provider.preset,
                provider_name=provider.name,
                thinking_enabled=bool(entry.thinking_enabled),
                thinking_effort=entry.thinking_effort,
            )
            for entry, provider in rows
        ],
        current_id=current_id,
    )
