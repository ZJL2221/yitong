"""管理员操作审计。

只记录会改变系统或账号状态的管理动作；普通用户的聊天、附件操作不写。
写审计不单独提交事务，跟调用方共用一个 commit，失败时一起回滚。
"""

import json
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from yitong.config import settings
from yitong.db.models import AuditLog, User


def client_ip(request: Request | None) -> str | None:
    """取客户端 IP；只有明确配置了信任反向代理时才读 X-Forwarded-For。

    直接暴露的服务如果无条件信任这个头，任何人都能伪造 IP 绕过限流、
    污染审计记录，所以默认关闭。
    """
    if request is None:
        return None
    if settings.trust_forwarded_for:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()[:64]
    return request.client.host[:64] if request.client else None


def write_audit(
    db: Session,
    actor: User,
    action: str,
    *,
    target_type: str | None = None,
    target_id: int | None = None,
    detail: dict[str, Any] | None = None,
    request: Request | None = None,
) -> None:
    """往当前事务里加一条审计记录；调用方负责 commit。"""
    db.add(
        AuditLog(
            actor_id=actor.id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            detail=json.dumps(detail, ensure_ascii=False) if detail else None,
            ip=client_ip(request),
        )
    )
