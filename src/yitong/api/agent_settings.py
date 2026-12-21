"""个性化设置：系统提示词与长期记忆，全局单行，仅管理员可改。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from yitong.agent.prompts import DEFAULT_SYSTEM_PROMPT
from yitong.audit import write_audit
from yitong.db.models import AgentSettings, User
from yitong.db.session import get_db
from yitong.security.dependencies import require_admin

router = APIRouter(prefix="/admin/agent-settings", tags=["admin"])

SETTINGS_ID = 1


class AgentSettingsOut(BaseModel):
    system_prompt: str
    long_term_memory: str


class AgentSettingsUpdate(BaseModel):
    system_prompt: str | None = Field(default=None, max_length=20000)
    long_term_memory: str | None = Field(default=None, max_length=50000)


def read_row(db: Session) -> AgentSettings:
    """没有记录时返回带默认值的临时对象，不写库。

    和 rag_settings 一样：column default 只在 INSERT 生效，
    内存里新建的对象字段是 None，所以这里必须显式给值。
    """
    row = db.get(AgentSettings, SETTINGS_ID)
    if row is not None:
        return row

    return AgentSettings(
        id=SETTINGS_ID,
        system_prompt=DEFAULT_SYSTEM_PROMPT,
        long_term_memory="",
    )


def _to_out(row: AgentSettings) -> AgentSettingsOut:
    return AgentSettingsOut(
        system_prompt=row.system_prompt or DEFAULT_SYSTEM_PROMPT,
        long_term_memory=row.long_term_memory or "",
    )


@router.get("", response_model=AgentSettingsOut)
def get_agent_settings(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AgentSettingsOut:
    return _to_out(read_row(db))


@router.put("", response_model=AgentSettingsOut)
def update_agent_settings(
    payload: AgentSettingsUpdate,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AgentSettingsOut:
    row = db.get(AgentSettings, SETTINGS_ID)
    if row is None:
        row = AgentSettings(id=SETTINGS_ID)
        db.add(row)

    if payload.system_prompt is not None:
        row.system_prompt = payload.system_prompt
    if payload.long_term_memory is not None:
        row.long_term_memory = payload.long_term_memory

    write_audit(
        db,
        admin,
        "agent.update",
        target_type="settings",
        detail={"fields": sorted(payload.model_dump(exclude_none=True))},
        request=request,
    )
    db.commit()
    db.refresh(row)
    return _to_out(row)
