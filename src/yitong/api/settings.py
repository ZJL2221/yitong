"""用户设置：语言、外观与对话偏好。"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from yitong.db.models import ModelCatalog, User, UserSettings
from yitong.db.session import get_db
from yitong.security.dependencies import get_current_user

router = APIRouter(prefix="/me/settings", tags=["settings"])

Language = Literal["zh", "en"]
Theme = Literal["light", "dark", "system"]


class SettingsOut(BaseModel):
    language: Language
    theme: Theme
    # 基础字号，前端按 15px 为 1 倍缩放
    font_size: int
    # 联网搜索开关：下次发消息默认是否联网
    web_search: bool
    # 用户自己选的模型；为空表示跟随全局默认
    model_id: int | None = None


class SettingsUpdate(BaseModel):
    language: Language | None = None
    theme: Theme | None = None
    font_size: int | None = Field(default=None, ge=12, le=24)
    web_search: bool | None = None
    model_id: int | None = None


def _get_or_default(db: Session, user: User) -> UserSettings:
    """没有记录时返回默认值，不写库；用户第一次改设置才落库。"""
    row = db.get(UserSettings, user.id)
    if row is None:
        row = UserSettings(
            user_id=user.id,
            language="zh",
            theme="light",
            font_size=18,
            web_search=False,
        )
    return row


@router.get("", response_model=SettingsOut)
def read_settings(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SettingsOut:
    row = _get_or_default(db, current_user)
    return SettingsOut(
        language=row.language,
        theme=row.theme,
        font_size=row.font_size,
        web_search=bool(row.web_search),
        model_id=row.model_id,
    )


@router.put("", response_model=SettingsOut)
def update_settings(
    payload: SettingsUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SettingsOut:
    row = db.get(UserSettings, current_user.id)
    if row is None:
        row = UserSettings(user_id=current_user.id)
        db.add(row)

    if payload.language is not None:
        row.language = payload.language
    if payload.theme is not None:
        row.theme = payload.theme
    if payload.font_size is not None:
        row.font_size = payload.font_size
    if payload.web_search is not None:
        row.web_search = payload.web_search
    if "model_id" in payload.model_fields_set:
        # 模型切换是管理员能力，普通用户即使直接调接口也不允许
        if current_user.role != "admin":
            raise HTTPException(status_code=403, detail="只有管理员可以切换模型")
        if payload.model_id is None:
            # 显式传 null：清掉个人选择，回到全局默认
            row.model_id = None
        else:
            model = db.get(ModelCatalog, payload.model_id)
            if model is None:
                raise HTTPException(status_code=400, detail="模型不存在")
            row.model_id = payload.model_id

    db.commit()
    db.refresh(row)
    return SettingsOut(
        language=row.language,
        theme=row.theme,
        font_size=row.font_size,
        web_search=bool(row.web_search),
        model_id=row.model_id,
    )
