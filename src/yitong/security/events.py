"""安全事件记录：风险输入、泄露拦截等写入数据库，方便管理员排查。"""

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from yitong.db.models import SecurityEvent


def record_event(
    db: Session,
    user_id: int | None,
    kind: str,
    detail: dict | None = None,
) -> None:
    db.add(
        SecurityEvent(
            user_id=user_id,
            kind=kind,
            detail=json.dumps(detail or {}, ensure_ascii=False),
        )
    )


def prune_events(db: Session, days: int) -> int:
    """删掉超过保留期的事件；启动时跑一次，避免表只增不减。

    返回删除条数，方便日志里确认到底清理了多少。
    """
    if days <= 0:
        return 0
    cutoff = datetime.now(UTC) - timedelta(days=days)
    result = db.execute(delete(SecurityEvent).where(SecurityEvent.created_at < cutoff))
    db.commit()
    return int(result.rowcount or 0)
