"""管理员用户管理：账号列表、详情、禁用/启用、角色、重置密码、删除、邀请码与审计。

密码策略：没有邮件服务，找回密码只能由管理员重置。重置后生成一次性的
临时密码，接口只回显一次，数据库里只存哈希。
"""

import json
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete as sa_delete
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from yitong.api.quotas import read_row as read_quota
from yitong.audit import write_audit
from yitong.db.models import (
    Attachment,
    AuditLog,
    ChatSession,
    Invite,
    InviteRedemption,
    Message,
    UsageDaily,
    User,
    UserSettings,
)
from yitong.db.session import get_db
from yitong.security.dependencies import require_admin
from yitong.security.password import hash_password
from yitong.timeparse import parse_iso_datetime
from yitong.usage import BEIJING, today_key

router = APIRouter(prefix="/admin", tags=["admin"])

# 临时密码用字母数字，去掉容易看错的 0/O/1/I/l
PASSWORD_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
PASSWORD_LENGTH = 12


class AdminUserRow(BaseModel):
    id: int
    email: str
    role: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None
    # 今天（北京时间）消耗的 token 与会话数，列表里直接展示
    today_tokens: int
    session_count: int


class AdminUserPage(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[AdminUserRow]


class AdminUserDetail(AdminUserRow):
    last_login_ip: str | None
    invite_code: str | None
    tokens_7d: int
    message_count: int
    attachment_count: int
    daily_quota: int
    remaining_tokens: int


class AdminUserUpdate(BaseModel):
    is_active: bool | None = None
    role: Literal["user", "admin"] | None = None


class ResetPasswordOut(BaseModel):
    temporary_password: str


class InviteCreate(BaseModel):
    email: EmailStr | None = None
    max_uses: int = Field(default=1, ge=1, le=100)
    expires_in_days: int | None = Field(default=None, ge=1, le=365)


class InviteOut(BaseModel):
    id: int
    code: str
    email: str | None
    max_uses: int
    used_count: int
    expires_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    # active / exhausted / expired / revoked，前端直接按状态显示
    status: str
    # 用这个码注册的账号邮箱
    used_by: list[str]


class AuditLogOut(BaseModel):
    id: int
    actor_email: str | None
    action: str
    target_type: str | None
    target_id: int | None
    detail: dict | None
    ip: str | None
    created_at: datetime


class AuditLogPage(BaseModel):
    total: int
    items: list[AuditLogOut]


def _aware(value: datetime | None) -> datetime | None:
    """SQLite 读出来的时间没有时区，统一补成 UTC 再比较。"""
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _invite_status(invite: Invite) -> str:
    if invite.revoked_at is not None:
        return "revoked"
    if invite.used_count >= invite.max_uses:
        return "exhausted"
    expires_at = _aware(invite.expires_at)
    if expires_at is not None and expires_at <= datetime.now(UTC):
        return "expired"
    return "active"


def _to_invite_out(invite: Invite, used_by: list[str]) -> InviteOut:
    return InviteOut(
        id=invite.id,
        code=invite.code,
        email=invite.email,
        max_uses=invite.max_uses,
        used_count=invite.used_count,
        expires_at=invite.expires_at,
        revoked_at=invite.revoked_at,
        created_at=invite.created_at,
        status=_invite_status(invite),
        used_by=used_by,
    )


def _active_admin_count(db: Session) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.role == "admin", User.is_active.is_(True))
        )
        or 0
    )


def _ensure_other_admin(db: Session, target: User) -> None:
    """不允许把最后一个可用管理员禁用、降级或删除，否则系统没人能管理。"""
    if target.role == "admin" and target.is_active and _active_admin_count(db) <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="至少需要保留一个可用管理员"
        )


def _generate_password() -> str:
    """临时密码保证同时有字母和数字，符合系统的密码强度要求。"""
    while True:
        value = "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(PASSWORD_LENGTH))
        if any(char.isalpha() for char in value) and any(char.isdigit() for char in value):
            return value


def _generate_invite_code(db: Session) -> str:
    while True:
        code = "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(10))
        if db.scalar(select(Invite.id).where(Invite.code == code)) is None:
            return code


def _remove_uploaded_files(attachments: list[Attachment]) -> None:
    """删除用户前清掉磁盘上的附件，文件没了也不影响删库。"""
    for item in attachments:
        for raw in (item.stored_path, item.text_path):
            if raw:
                Path(raw).unlink(missing_ok=True)


def _today_stats(db: Session, user_ids: list[int]) -> dict[int, tuple[int, int]]:
    """一次查出这一页用户的今日 token 与会话数，避免每行两条 SQL。"""
    if not user_ids:
        return {}

    tokens = dict(
        db.execute(
            select(UsageDaily.user_id, UsageDaily.tokens).where(
                UsageDaily.user_id.in_(user_ids),
                UsageDaily.day == today_key(),
            )
        ).all()
    )
    sessions = dict(
        db.execute(
            select(ChatSession.user_id, func.count())
            .where(ChatSession.user_id.in_(user_ids))
            .group_by(ChatSession.user_id)
        ).all()
    )
    return {
        user_id: (int(tokens.get(user_id, 0)), int(sessions.get(user_id, 0)))
        for user_id in user_ids
    }


def _to_row(user: User, stats: dict[int, tuple[int, int]]) -> AdminUserRow:
    today_tokens, session_count = stats.get(user.id, (0, 0))
    return AdminUserRow(
        id=user.id,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        today_tokens=today_tokens,
        session_count=session_count,
    )


@router.get("/users", response_model=AdminUserPage)
def list_users(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str | None, Query(max_length=255)] = None,
    role: Annotated[str | None, Query(pattern="^(user|admin)$")] = None,
    status_filter: Annotated[str | None, Query(alias="status", pattern="^(active|inactive)$")] = None,
    activity: Annotated[str | None, Query(pattern="^(never|stale7)$")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> AdminUserPage:
    """账号列表：邮箱搜索、角色/状态/活跃度筛选，分页返回。"""
    conditions = []
    if q and q.strip():
        conditions.append(func.lower(User.email).like(f"%{q.strip().lower()}%"))
    if role:
        conditions.append(User.role == role)
    if status_filter == "active":
        conditions.append(User.is_active.is_(True))
    elif status_filter == "inactive":
        conditions.append(User.is_active.is_(False))
    if activity == "never":
        conditions.append(User.last_login_at.is_(None))
    elif activity == "stale7":
        conditions.append(User.last_login_at.is_not(None))
        conditions.append(
            User.last_login_at < datetime.now(UTC) - timedelta(days=7)
        )

    total = int(
        db.scalar(select(func.count()).select_from(User).where(*conditions)) or 0
    )
    users = db.scalars(
        select(User)
        .where(*conditions)
        .order_by(User.id.asc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()

    stats = _today_stats(db, [user.id for user in users])
    return AdminUserPage(
        total=total,
        page=page,
        page_size=page_size,
        items=[_to_row(user, stats) for user in users],
    )


@router.get("/users/{user_id}", response_model=AdminUserDetail)
def get_user(
    user_id: int,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminUserDetail:
    """用户详情：用量、内容量、邀请码与登录 IP，删除前也用它做数据摘要。"""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    today = today_key()
    seven_days_ago = (datetime.now(BEIJING) - timedelta(days=6)).strftime("%Y-%m-%d")

    today_tokens = int(
        db.scalar(
            select(func.coalesce(func.sum(UsageDaily.tokens), 0)).where(
                UsageDaily.user_id == user.id, UsageDaily.day == today
            )
        )
        or 0
    )
    tokens_7d = int(
        db.scalar(
            select(func.coalesce(func.sum(UsageDaily.tokens), 0)).where(
                UsageDaily.user_id == user.id, UsageDaily.day >= seven_days_ago
            )
        )
        or 0
    )
    session_count = int(
        db.scalar(
            select(func.count())
            .select_from(ChatSession)
            .where(ChatSession.user_id == user.id)
        )
        or 0
    )
    message_count = int(
        db.scalar(
            select(func.count())
            .select_from(Message)
            .join(ChatSession, ChatSession.id == Message.session_id)
            .where(ChatSession.user_id == user.id)
        )
        or 0
    )
    attachment_count = int(
        db.scalar(
            select(func.count())
            .select_from(Attachment)
            .where(Attachment.user_id == user.id)
        )
        or 0
    )

    invite_code = db.scalar(
        select(Invite.code)
        .join(InviteRedemption, InviteRedemption.invite_id == Invite.id)
        .where(InviteRedemption.user_id == user.id)
    )
    daily_quota = read_quota(db).user_daily_tokens

    return AdminUserDetail(
        id=user.id,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        last_login_ip=user.last_login_ip,
        today_tokens=today_tokens,
        session_count=session_count,
        invite_code=invite_code,
        tokens_7d=tokens_7d,
        message_count=message_count,
        attachment_count=attachment_count,
        daily_quota=daily_quota,
        remaining_tokens=max(0, daily_quota - today_tokens),
    )


@router.patch("/users/{user_id}", response_model=AdminUserRow)
def update_user(
    user_id: int,
    payload: AdminUserUpdate,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminUserRow:
    """禁用/启用、调整角色；禁用会让已签发的 token 全部失效。"""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    if payload.is_active is not None and payload.is_active != user.is_active:
        if user.id == admin.id and not payload.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="不能禁用自己"
            )
        if not payload.is_active:
            _ensure_other_admin(db, user)
        user.is_active = payload.is_active
        if not payload.is_active:
            user.token_version += 1
        write_audit(
            db,
            admin,
            "user.enable" if payload.is_active else "user.disable",
            target_type="user",
            target_id=user.id,
            detail={"email": user.email},
            request=request,
        )

    if payload.role is not None and payload.role != user.role:
        if user.id == admin.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="不能修改自己的角色"
            )
        if payload.role == "user":
            _ensure_other_admin(db, user)
        previous = user.role
        user.role = payload.role
        write_audit(
            db,
            admin,
            "user.role",
            target_type="user",
            target_id=user.id,
            detail={"email": user.email, "from": previous, "to": payload.role},
            request=request,
        )

    db.commit()
    db.refresh(user)
    return _to_row(user, _today_stats(db, [user.id]))


@router.post("/users/{user_id}/reset-password", response_model=ResetPasswordOut)
def reset_password(
    user_id: int,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> ResetPasswordOut:
    """生成临时密码，只在这里返回一次；同时踢掉该用户所有旧登录。"""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    temporary = _generate_password()
    user.password_hash = hash_password(temporary)
    user.token_version += 1
    write_audit(
        db,
        admin,
        "user.reset_password",
        target_type="user",
        target_id=user.id,
        detail={"email": user.email},
        request=request,
    )
    db.commit()
    return ResetPasswordOut(temporary_password=temporary)


@router.post("/users/{user_id}/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(
    user_id: int,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """只让该账号所有旧 token 失效，不禁用、不改密码。"""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    if user.id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="当前账号请使用「退出登录」",
        )

    user.token_version += 1
    write_audit(
        db,
        admin,
        "user.logout_all",
        target_type="user",
        target_id=user.id,
        detail={"email": user.email},
        request=request,
    )
    db.commit()


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """删除账号及其会话、消息、附件、设置与用量记录。"""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    if user.id == admin.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不能删除自己")
    _ensure_other_admin(db, user)

    attachments = db.scalars(
        select(Attachment).where(Attachment.user_id == user.id)
    ).all()
    _remove_uploaded_files(list(attachments))

    # 显式清掉所有挂在这个账号下的记录；SQLite 测试库不强制外键，不能只靠级联
    db.execute(sa_delete(Attachment).where(Attachment.user_id == user.id))
    db.execute(sa_delete(UserSettings).where(UserSettings.user_id == user.id))
    db.execute(sa_delete(UsageDaily).where(UsageDaily.user_id == user.id))
    db.execute(sa_delete(InviteRedemption).where(InviteRedemption.user_id == user.id))
    write_audit(
        db,
        admin,
        "user.delete",
        target_type="user",
        target_id=user.id,
        detail={"email": user.email},
        request=request,
    )
    db.delete(user)
    db.commit()


def _invite_users(db: Session, invite_ids: list[int]) -> dict[int, list[str]]:
    """一次查出这一页邀请码的使用者邮箱。"""
    if not invite_ids:
        return {}
    rows = db.execute(
        select(InviteRedemption.invite_id, User.email)
        .join(User, User.id == InviteRedemption.user_id)
        .where(InviteRedemption.invite_id.in_(invite_ids))
        .order_by(InviteRedemption.id.asc())
    ).all()
    result: dict[int, list[str]] = {}
    for invite_id, email in rows:
        result.setdefault(invite_id, []).append(email)
    return result


@router.get("/invites", response_model=list[InviteOut])
def list_invites(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[InviteOut]:
    invites = db.scalars(select(Invite).order_by(Invite.id.desc())).all()
    used = _invite_users(db, [invite.id for invite in invites])
    return [_to_invite_out(invite, used.get(invite.id, [])) for invite in invites]


@router.post("/invites", response_model=InviteOut, status_code=status.HTTP_201_CREATED)
def create_invite(
    payload: InviteCreate,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> InviteOut:
    expires_at = (
        datetime.now(UTC) + timedelta(days=payload.expires_in_days)
        if payload.expires_in_days
        else None
    )
    invite = Invite(
        code=_generate_invite_code(db),
        email=str(payload.email) if payload.email else None,
        max_uses=payload.max_uses,
        used_count=0,
        expires_at=expires_at,
        created_by=admin.id,
    )
    db.add(invite)
    db.flush()
    write_audit(
        db,
        admin,
        "invite.create",
        target_type="invite",
        target_id=invite.id,
        detail={"code": invite.code, "email": invite.email, "max_uses": invite.max_uses},
        request=request,
    )
    db.commit()
    db.refresh(invite)
    return _to_invite_out(invite, [])


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invite(
    invite_id: int,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """作废邀请码：保留记录，已注册的账号不受影响。"""
    invite = db.get(Invite, invite_id)
    if invite is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="邀请码不存在")
    if invite.revoked_at is None:
        invite.revoked_at = datetime.now(UTC)
        write_audit(
            db,
            admin,
            "invite.revoke",
            target_type="invite",
            target_id=invite.id,
            detail={"code": invite.code},
            request=request,
        )
    db.commit()


@router.get("/audit-logs", response_model=AuditLogPage)
def list_audit_logs(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    action: Annotated[str | None, Query(max_length=50)] = None,
    actor: Annotated[str | None, Query(max_length=255)] = None,
    start: str | None = None,
    end: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditLogPage:
    """审计日志：按动作、操作人邮箱、时间段筛选。"""
    conditions = []
    if action:
        conditions.append(AuditLog.action == action)
    if actor and actor.strip():
        conditions.append(func.lower(User.email).like(f"%{actor.strip().lower()}%"))
    start_at = parse_iso_datetime(start)
    end_at = parse_iso_datetime(end)
    if start_at is not None:
        conditions.append(AuditLog.created_at >= start_at)
    if end_at is not None:
        conditions.append(AuditLog.created_at <= end_at)

    total = int(
        db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .join(User, User.id == AuditLog.actor_id, isouter=True)
            .where(*conditions)
        )
        or 0
    )
    rows = db.execute(
        select(AuditLog, User.email)
        .join(User, User.id == AuditLog.actor_id, isouter=True)
        .where(*conditions)
        .order_by(AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    items: list[AuditLogOut] = []
    for log, actor_email in rows:
        detail: dict | None = None
        if log.detail:
            try:
                parsed = json.loads(log.detail)
                detail = parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                detail = None
        items.append(
            AuditLogOut(
                id=log.id,
                actor_email=actor_email,
                action=log.action,
                target_type=log.target_type,
                target_id=log.target_id,
                detail=detail,
                ip=log.ip,
                created_at=log.created_at,
            )
        )

    return AuditLogPage(total=total, items=items)
