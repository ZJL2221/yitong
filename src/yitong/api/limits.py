"""普通用户可见的运行限制：用于前端提前提示。"""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from yitong.api.context_settings import read_row as read_context_settings
from yitong.db.models import User
from yitong.db.session import get_db
from yitong.security.dependencies import get_current_user

router = APIRouter(prefix="/me", tags=["me"])


class LimitsOut(BaseModel):
    max_input_tokens: int
    # 单轮附件最多占用的 token，前端据此提前提示会被截断
    attachment_token_budget: int


@router.get("/limits", response_model=LimitsOut)
def get_limits(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> LimitsOut:
    context = read_context_settings(db)
    return LimitsOut(
        max_input_tokens=context.max_input_tokens,
        attachment_token_budget=context.attachment_tokens,
    )
