"""认证接口：邀请码注册、登录、当前用户。

注册采用邀请码制：只有管理员能发码，避免公网部署后被陌生人刷账号。
第一个账号是初始化管理员，不需要邀请码；之后一律需要有效邀请码。
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

import yitong.rate_limit as rate_limit
from yitong.audit import client_ip
from yitong.db.models import Invite, InviteRedemption, User
from yitong.db.session import get_db
from yitong.security.dependencies import get_current_user
from yitong.security.events import record_event
from yitong.security.password import (
    hash_password,
    password_hash,
    password_problem,
    verify_password,
)
from yitong.security.token import create_access_token

router = APIRouter(prefix="/auth", tags=["auth"])

DUMMY_HASH = password_hash.hash("dummy-password")
INVALID_INVITE = "邀请码无效或已过期"


class RegisterRequest(BaseModel):
    email: EmailStr
    # 长度和强度统一在接口里校验，返回中文提示而不是 Pydantic 的数组错误
    password: str = Field(..., min_length=1, max_length=128)
    # 初始化管理员不需要；之后的账号必须带管理员发的邀请码
    invite_code: str | None = Field(default=None, max_length=64)


class UserPublic(BaseModel):
    id: int
    email: EmailStr
    role: str

    model_config = {"from_attributes": True}


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=1, max_length=128)


def authenticate_user(db: Session, email: str, password: str) -> User | None:
    """查用户并校验密码；查不到也跑一次哈希，减少时间差。"""
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        verify_password(password, DUMMY_HASH)
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def _usable_invite(db: Session, code: str | None, email: str) -> Invite | None:
    """校验邀请码：存在、未作废、未过期、次数没用完、邮箱匹配。"""
    if not code or not code.strip():
        return None

    invite = db.scalar(select(Invite).where(Invite.code == code.strip()))
    if invite is None or invite.revoked_at is not None:
        return None
    if invite.used_count >= invite.max_uses:
        return None

    expires_at = invite.expires_at
    if expires_at is not None:
        # SQLite 读出来没有时区，统一按 UTC 比较
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= datetime.now(UTC):
            return None

    if invite.email and invite.email.strip().lower() != email.strip().lower():
        return None
    return invite


@router.post("/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    http_request: Request,
    db: Session = Depends(get_db),
) -> User:
    rate_limit.check_register(client_ip(http_request))

    problem = password_problem(payload.password, str(payload.email))
    if problem is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=problem)

    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该邮箱已注册")

    is_first_user = db.scalar(select(User.id).limit(1)) is None
    invite: Invite | None = None
    if not is_first_user:
        invite = _usable_invite(db, payload.invite_code, str(payload.email))
        if invite is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=INVALID_INVITE
            )

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        role="admin" if is_first_user else "user",
    )
    db.add(user)
    if invite is not None:
        invite.used_count += 1
        db.flush()
        db.add(InviteRedemption(invite_id=invite.id, user_id=user.id))
    db.commit()
    db.refresh(user)
    return user


def _record_login_event(
    db: Session,
    kind: str,
    email: str,
    ip: str | None,
    reason: str,
    user_id: int | None = None,
) -> None:
    """只给真实存在的账号留记录，否则随机邮箱能把安全事件表灌满。

    被限流的请求不单独记录：它前面的登录失败已经落库，而且 429 不会
    增加计数，攻击者可以无限重放，记下来只会把表撑大。
    """
    owner_id = user_id
    if owner_id is None:
        owner_id = db.scalar(select(User.id).where(User.email == email))
    if owner_id is None:
        return
    record_event(
        db, owner_id, kind, {"email": email.strip()[:255], "ip": ip, "reason": reason}
    )
    db.commit()


@router.post("/login", response_model=Token)
def login(
    request: Request,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Annotated[Session, Depends(get_db)],
) -> Token:
    ip = client_ip(request)
    # 先看失败次数，超过上限时连密码都不验，防止暴力尝试
    rate_limit.check_login(ip, form_data.username)

    user = authenticate_user(db, form_data.username, form_data.password)
    if user is None:
        rate_limit.record_login_failure(ip, form_data.username)
        _record_login_event(db, "login_failed", form_data.username, ip, "bad_password")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="邮箱或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        rate_limit.record_login_failure(ip, form_data.username)
        _record_login_event(
            db, "login_failed", form_data.username, ip, "disabled", user_id=user.id
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="账号已被禁用，请联系管理员"
        )

    # 登录成功清空失败计数，避免正常使用被历史失败拖累
    rate_limit.clear_login_failures(ip, form_data.username)
    user.last_login_at = datetime.now(UTC)
    user.last_login_ip = ip
    db.commit()

    token = create_access_token(subject=str(user.id), token_version=user.token_version)
    return Token(access_token=token)


@router.get("/me", response_model=UserPublic)
def me(current_user: Annotated[User, Depends(get_current_user)]) -> User:
    return current_user


@router.post("/change-password", response_model=Token)
def change_password(
    payload: ChangePasswordRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Token:
    """用户自己改密码：校验旧密码，成功后旧密码与旧 token 全部失效。

    返回新 token，让当前这台设备保持登录；其他设备需要重新登录。
    管理员重置后发的临时密码，也走这个接口改成正式密码。
    """
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="当前密码不正确")
    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="新密码不能与当前密码相同"
        )

    problem = password_problem(payload.new_password, current_user.email)
    if problem is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=problem)

    current_user.password_hash = hash_password(payload.new_password)
    current_user.token_version += 1
    db.commit()
    db.refresh(current_user)

    token = create_access_token(
        subject=str(current_user.id), token_version=current_user.token_version
    )
    return Token(access_token=token)
