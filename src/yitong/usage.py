"""用量统计：按北京时间自然日累计 token。

为什么不用 ZoneInfo("Asia/Shanghai")：
Windows 默认没有 IANA 时区库，需要额外装 tzdata。中国没有夏令时，
固定 UTC+8 更简单，也不会多一个运行时依赖。
"""

from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from yitong.db.models import UsageDaily

BEIJING = timezone(timedelta(hours=8))


def today_key() -> str:
    """返回北京时间的日期键，例如 2026-12-12。"""
    return datetime.now(BEIJING).strftime("%Y-%m-%d")


def estimate_tokens(text: str) -> int:
    """粗略估算 token：中文约 1 字 1 token，其他字符约 3 个 1 token。

    不引入 tiktoken 这类模型专用分词器：Qwen、DeepSeek 等分词规则不同，
    估算值的用途是控制上下文预算，宁可略保守。
    """
    if not text:
        return 0

    cjk = sum(1 for char in text if "\u4e00" <= char <= "\u9fff")
    other = len(text) - cjk
    return max(1, cjk + (other + 2) // 3)


def truncate_to_tokens(text: str, max_tokens: int) -> str:
    """按估算 token 截断文本，保留开头部分。"""
    if max_tokens <= 0:
        return ""
    if estimate_tokens(text) <= max_tokens:
        return text

    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if estimate_tokens(text[:middle]) <= max_tokens:
            low = middle
        else:
            high = middle - 1
    return text[:low]


def extract_tokens(message) -> int:
    """从模型回复里取 token 数，兼容 LangChain 与 Ollama 两种字段。"""
    usage = getattr(message, "usage_metadata", None)
    if isinstance(usage, dict):
        total = usage.get("total_tokens")
        if isinstance(total, int) and total > 0:
            return total
        input_tokens = usage.get("input_tokens") or 0
        output_tokens = usage.get("output_tokens") or 0
        if input_tokens or output_tokens:
            return int(input_tokens) + int(output_tokens)

    meta = getattr(message, "response_metadata", None) or {}
    prompt = meta.get("prompt_eval_count") or 0
    completion = meta.get("eval_count") or 0
    if prompt or completion:
        return int(prompt) + int(completion)

    return 0


def get_user_tokens(db: Session, user_id: int, day: str) -> int:
    value = db.scalar(
        select(func.coalesce(func.sum(UsageDaily.tokens), 0)).where(
            UsageDaily.user_id == user_id,
            UsageDaily.day == day,
        )
    )
    return int(value or 0)


def get_site_tokens(db: Session, day: str) -> int:
    value = db.scalar(
        select(func.coalesce(func.sum(UsageDaily.tokens), 0)).where(UsageDaily.day == day)
    )
    return int(value or 0)


def _dialect_insert(db: Session):
    """按数据库方言选 INSERT 构造器。

    SQLite 和 PostgreSQL 都支持 ON CONFLICT，但要用各自的 dialects 版本，
    写死 sqlite 的话切 PostgreSQL 会直接报错。
    """
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    return insert


def add_user_tokens(db: Session, user_id: int, day: str, tokens: int) -> None:
    """原子累加：同一天同一用户只保留一行。

    用 INSERT ... ON CONFLICT 而不是先查再改，避免并发请求互相覆盖。
    """
    if tokens <= 0:
        return

    now = datetime.now(UTC)
    statement = _dialect_insert(db)(UsageDaily).values(
        user_id=user_id,
        day=day,
        tokens=tokens,
        updated_at=now,
    )
    statement = statement.on_conflict_do_update(
        index_elements=["user_id", "day"],
        set_={
            "tokens": UsageDaily.tokens + tokens,
            "updated_at": now,
        },
    )
    db.execute(statement)
