"""内存滑动窗口限流：聊天按用户、登录按 IP + 邮箱、注册按 IP。

单进程有效；重启会清空计数。多实例部署时换成 Redis 即可。
"""

from collections import defaultdict, deque
from threading import Lock
from time import monotonic

from fastapi import HTTPException, status

from yitong.config import settings

CHAT_WINDOW_SECONDS = 60.0
REGISTER_WINDOW_SECONDS = 3600.0

_buckets: dict[str, deque[float]] = defaultdict(deque)
_lock = Lock()


def _check_bucket(key: str, limit: int, window_seconds: float, detail: str) -> None:
    """当前窗口内次数已达上限就 429；否则记一次。"""
    if limit <= 0:
        return

    now = monotonic()
    cutoff = now - window_seconds
    with _lock:
        bucket = _buckets[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=detail,
                headers={"Retry-After": str(int(window_seconds))},
            )
        bucket.append(now)


def check(user_id: int, role: str) -> None:
    """普通用户每分钟最多 N 次；管理员直接放行。"""
    if role == "admin":
        return
    _check_bucket(
        f"chat:{user_id}",
        settings.rate_limit_per_minute,
        CHAT_WINDOW_SECONDS,
        "请求过于频繁，请稍后再试",
    )


def _login_key(ip: str | None, email: str) -> str:
    return f"login:{ip or '-'}:{email.strip().lower()}"


def check_login(ip: str | None, email: str) -> None:
    """登录前检查失败次数，超过上限直接拒绝，不再验密码。"""
    limit = settings.login_max_failures
    if limit <= 0:
        return

    window = settings.login_window_minutes * 60
    now = monotonic()
    cutoff = now - window
    with _lock:
        bucket = _buckets[_login_key(ip, email)]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="登录尝试过于频繁，请稍后再试",
                headers={"Retry-After": str(int(window))},
            )


def record_login_failure(ip: str | None, email: str) -> None:
    with _lock:
        _buckets[_login_key(ip, email)].append(monotonic())


def clear_login_failures(ip: str | None, email: str) -> None:
    with _lock:
        _buckets.pop(_login_key(ip, email), None)


def check_register(ip: str | None) -> None:
    """注册按 IP 限速，防止批量刷邀请码或建号。"""
    _check_bucket(
        f"register:{ip or '-'}",
        settings.register_max_per_hour,
        REGISTER_WINDOW_SECONDS,
        "注册过于频繁，请稍后再试",
    )


def reset() -> None:
    """测试用：清空所有计数。"""
    with _lock:
        _buckets.clear()
