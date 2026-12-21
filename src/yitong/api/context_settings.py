"""上下文管理：全局单行，仅管理员可改。

预算优先级：系统提示 → 长期记忆 → 当前输入（问题 + 本轮附件）
→ 检索资料 → 历史消息（含已发送附件）。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from yitong.audit import write_audit
from yitong.db.models import ContextSettings, User
from yitong.db.session import get_db
from yitong.security.dependencies import require_admin

router = APIRouter(prefix="/admin/context-settings", tags=["admin"])

SETTINGS_ID = 1
DEFAULT_MAX_INPUT = 8000
DEFAULT_MAX_CONTEXT = 32000
DEFAULT_MAX_HISTORY = 6000
DEFAULT_MAX_OUTPUT = 4096
DEFAULT_ATTACHMENT_TOKENS = 8000
DEFAULT_RETRIEVAL_TOKENS = 5000
DEFAULT_LONG_TERM_TOKENS = 2000
DEFAULT_TOOL_ROUNDS = 3


class ContextSettingsOut(BaseModel):
    max_input_tokens: int
    max_context_tokens: int
    max_history_tokens: int
    max_output_tokens: int
    attachment_tokens: int
    retrieval_tokens: int
    long_term_memory_tokens: int
    tool_max_rounds: int


class ContextSettingsUpdate(BaseModel):
    max_input_tokens: int | None = Field(default=None, ge=100, le=32000)
    max_context_tokens: int | None = Field(default=None, ge=4000, le=128000)
    max_history_tokens: int | None = Field(default=None, ge=0, le=64000)
    max_output_tokens: int | None = Field(default=None, ge=64, le=16384)
    attachment_tokens: int | None = Field(default=None, ge=500, le=32000)
    retrieval_tokens: int | None = Field(default=None, ge=0, le=20000)
    long_term_memory_tokens: int | None = Field(default=None, ge=0, le=8000)
    tool_max_rounds: int | None = Field(default=None, ge=1, le=10)


def read_row(db: Session) -> ContextSettings:
    """没有记录时返回默认值，不写库。"""
    row = db.get(ContextSettings, SETTINGS_ID)
    if row is not None:
        return row

    return ContextSettings(
        id=SETTINGS_ID,
        max_input_tokens=DEFAULT_MAX_INPUT,
        max_context_tokens=DEFAULT_MAX_CONTEXT,
        max_history_tokens=DEFAULT_MAX_HISTORY,
        max_output_tokens=DEFAULT_MAX_OUTPUT,
        attachment_tokens=DEFAULT_ATTACHMENT_TOKENS,
        retrieval_tokens=DEFAULT_RETRIEVAL_TOKENS,
        long_term_memory_tokens=DEFAULT_LONG_TERM_TOKENS,
        tool_max_rounds=DEFAULT_TOOL_ROUNDS,
    )


def _to_out(row: ContextSettings) -> ContextSettingsOut:
    return ContextSettingsOut(
        max_input_tokens=row.max_input_tokens,
        max_context_tokens=row.max_context_tokens,
        max_history_tokens=row.max_history_tokens,
        max_output_tokens=row.max_output_tokens,
        attachment_tokens=row.attachment_tokens,
        retrieval_tokens=row.retrieval_tokens,
        long_term_memory_tokens=row.long_term_memory_tokens,
        tool_max_rounds=row.tool_max_rounds,
    )


@router.get("", response_model=ContextSettingsOut)
def get_settings(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> ContextSettingsOut:
    return _to_out(read_row(db))


@router.put("", response_model=ContextSettingsOut)
def update_settings(
    payload: ContextSettingsUpdate,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> ContextSettingsOut:
    row = db.get(ContextSettings, SETTINGS_ID)
    if row is None:
        row = ContextSettings(
            id=SETTINGS_ID,
            max_input_tokens=DEFAULT_MAX_INPUT,
            max_context_tokens=DEFAULT_MAX_CONTEXT,
            max_history_tokens=DEFAULT_MAX_HISTORY,
            max_output_tokens=DEFAULT_MAX_OUTPUT,
            attachment_tokens=DEFAULT_ATTACHMENT_TOKENS,
            retrieval_tokens=DEFAULT_RETRIEVAL_TOKENS,
            long_term_memory_tokens=DEFAULT_LONG_TERM_TOKENS,
            tool_max_rounds=DEFAULT_TOOL_ROUNDS,
        )
        db.add(row)

    for field in (
        "max_input_tokens",
        "max_context_tokens",
        "max_history_tokens",
        "max_output_tokens",
        "attachment_tokens",
        "retrieval_tokens",
        "long_term_memory_tokens",
        "tool_max_rounds",
    ):
        value = getattr(payload, field)
        if value is not None:
            setattr(row, field, value)

    write_audit(
        db,
        admin,
        "context.update",
        target_type="settings",
        detail=payload.model_dump(exclude_none=True),
        request=request,
    )
    db.commit()
    db.refresh(row)
    return _to_out(row)
