"""安全事件查询：管理员查看风险输入、拦截和泄露记录。"""

import json
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from yitong.db.models import SecurityEvent, User
from yitong.db.session import get_db
from yitong.security.dependencies import require_admin
from yitong.timeparse import parse_iso_datetime

router = APIRouter(prefix="/admin/security-events", tags=["admin"])


class SecurityEventOut(BaseModel):
    id: int
    user_id: int | None
    user_email: str | None
    kind: str
    detail: dict = Field(default_factory=dict)
    created_at: str


class SecurityEventPage(BaseModel):
    total: int
    items: list[SecurityEventOut]


class SecuritySummaryOut(BaseModel):
    days: int
    total: int
    by_kind: dict[str, int]


@router.get("", response_model=SecurityEventPage)
def list_events(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    kind: Annotated[str | None, Query(max_length=50)] = None,
    user: Annotated[str | None, Query(max_length=255)] = None,
    start: str | None = None,
    end: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SecurityEventPage:
    """安全事件：按类型、用户邮箱、时间段筛选，分页返回。"""
    conditions = []
    if kind:
        conditions.append(SecurityEvent.kind == kind)
    if user and user.strip():
        conditions.append(func.lower(User.email).like(f"%{user.strip().lower()}%"))
    start_at = parse_iso_datetime(start)
    end_at = parse_iso_datetime(end)
    if start_at is not None:
        conditions.append(SecurityEvent.created_at >= start_at)
    if end_at is not None:
        conditions.append(SecurityEvent.created_at <= end_at)

    total = int(
        db.scalar(
            select(func.count())
            .select_from(SecurityEvent)
            .outerjoin(User, SecurityEvent.user_id == User.id)
            .where(*conditions)
        )
        or 0
    )

    rows = db.execute(
        select(SecurityEvent, User.email)
        .outerjoin(User, SecurityEvent.user_id == User.id)
        .where(*conditions)
        .order_by(SecurityEvent.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    items: list[SecurityEventOut] = []
    for event, email in rows:
        try:
            detail = json.loads(event.detail) if event.detail else {}
        except (json.JSONDecodeError, TypeError):
            detail = {}
        items.append(
            SecurityEventOut(
                id=event.id,
                user_id=event.user_id,
                user_email=email,
                kind=event.kind,
                detail=detail if isinstance(detail, dict) else {},
                created_at=event.created_at.isoformat(),
            )
        )
    return SecurityEventPage(total=total, items=items)


@router.get("/summary", response_model=SecuritySummaryOut)
def summary(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    days: int = Query(default=7, ge=1, le=90),
) -> SecuritySummaryOut:
    since = datetime.now(UTC) - timedelta(days=days)
    rows = db.execute(
        select(SecurityEvent.kind, func.count())
        .where(SecurityEvent.created_at >= since)
        .group_by(SecurityEvent.kind)
    ).all()
    by_kind = {kind: count for kind, count in rows}
    return SecuritySummaryOut(
        days=days,
        total=sum(by_kind.values()),
        by_kind=by_kind,
    )
