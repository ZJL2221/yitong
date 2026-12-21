"""JWT 令牌：签发与校验。"""

from datetime import UTC, datetime, timedelta

import jwt

from yitong.config import settings


def create_access_token(
    subject: str,
    token_version: int = 0,
    expires_minutes: int | None = None,
) -> str:
    """签发 token；sub 放用户 id，ver 对应用户当前的 token_version。"""
    minutes = expires_minutes or settings.access_token_expire_minutes
    expire = datetime.now(UTC) + timedelta(minutes=minutes)
    payload = {"sub": subject, "ver": token_version, "exp": expire}
    return jwt.encode(
        payload,
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> dict:
    """校验签名与过期时间；失败会抛 jwt.InvalidTokenError。"""
    return jwt.decode(
        token,
        settings.jwt_secret.get_secret_value(),
        algorithms=[settings.jwt_algorithm],
    )
