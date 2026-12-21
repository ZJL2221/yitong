"""用量配额：全局单行，仅管理员可改；用量按北京时间自然日统计。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from yitong.audit import write_audit
from yitong.db.models import QuotaSettings, UsageDaily, User
from yitong.db.session import get_db
from yitong.security.dependencies import require_admin
from yitong.usage import today_key

router = APIRouter(prefix="/admin/quotas", tags=["admin"])

QUOTA_ID = 1
DEFAULT_USER_DAILY = 1_000_000
DEFAULT_SITE_DAILY = 10_000_000


class QuotaOut(BaseModel):
    user_daily_tokens: int
    site_daily_tokens: int


class QuotaUpdate(BaseModel):
    user_daily_tokens: int | None = Field(default=None, ge=1)
    site_daily_tokens: int | None = Field(default=None, ge=1)


class UserUsageOut(BaseModel):
    user_id: int
    email: str
    tokens: int


class UsageOut(BaseModel):
    day: str
    site_tokens: int
    user_count: int
    users: list[UserUsageOut]


def read_row(db: Session) -> QuotaSettings:
    """没有记录时返回带默认值的对象，不写库。"""
    row = db.get(QuotaSettings, QUOTA_ID)
    if row is not None:
        return row

    return QuotaSettings(
        id=QUOTA_ID,
        user_daily_tokens=DEFAULT_USER_DAILY,
        site_daily_tokens=DEFAULT_SITE_DAILY,
    )


def _to_out(row: QuotaSettings) -> QuotaOut:
    return QuotaOut(
        user_daily_tokens=row.user_daily_tokens,
        site_daily_tokens=row.site_daily_tokens,
    )


@router.get("", response_model=QuotaOut)
def get_quotas(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> QuotaOut:
    return _to_out(read_row(db))


@router.put("", response_model=QuotaOut)
def update_quotas(
    payload: QuotaUpdate,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> QuotaOut:
    row = db.get(QuotaSettings, QUOTA_ID)
    if row is None:
        row = QuotaSettings(
            id=QUOTA_ID,
            user_daily_tokens=DEFAULT_USER_DAILY,
            site_daily_tokens=DEFAULT_SITE_DAILY,
        )
        db.add(row)

    if payload.user_daily_tokens is not None:
        row.user_daily_tokens = payload.user_daily_tokens
    if payload.site_daily_tokens is not None:
        row.site_daily_tokens = payload.site_daily_tokens

    write_audit(
        db,
        admin,
        "quota.update",
        target_type="settings",
        detail=payload.model_dump(exclude_none=True),
        request=request,
    )
    db.commit()
    db.refresh(row)
    return _to_out(row)


@router.get("/usage", response_model=UsageOut)
def get_usage(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> UsageOut:
    """今日用量：全站合计 + 每个用户一行，按用量倒序。

    管理员不写 usage_daily，所以这里不会出现管理员账号，和扣减规则一致。
    """
    day = today_key()
    rows = db.execute(
        select(UsageDaily.user_id, UsageDaily.tokens, User.email)
        .join(User, User.id == UsageDaily.user_id, isouter=True)
        .where(UsageDaily.day == day)
        .order_by(UsageDaily.tokens.desc())
    ).all()

    users = [
        UserUsageOut(
            user_id=row.user_id,
            email=row.email or "已删除用户",
            tokens=int(row.tokens),
        )
        for row in rows
    ]
    return UsageOut(
        day=day,
        site_tokens=sum(item.tokens for item in users),
        user_count=len(users),
        users=users,
    )
