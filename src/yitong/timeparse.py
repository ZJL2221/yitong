"""查询参数里的时间解析：审计日志和安全事件筛选共用。"""

from datetime import UTC, datetime

from fastapi import HTTPException, status


def parse_iso_datetime(value: str | None) -> datetime | None:
    """接受前端传来的 ISO 时间；没有时区的按 UTC 处理。"""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="时间格式不正确"
        ) from exc
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
