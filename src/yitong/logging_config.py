"""结构化日志：每行一个 JSON，带请求 ID。"""

import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from yitong.config import settings

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class JsonFormatter(logging.Formatter):
    """把日志记录转成一行 JSON，方便收集和检索。"""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_var.get(),
        }

        for key in ("method", "path", "status", "duration_ms", "user_id", "tokens", "failed"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    """应用启动时统一日志格式；uvicorn 自己的启动日志不受影响。

    log_dir 非空时同时写文件并按大小轮转，留空只写 stdout。
    """
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    formatter = JsonFormatter()
    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    handlers: list[logging.Handler] = [stream]

    if settings.log_dir:
        log_path = Path(settings.log_dir)
        log_path.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_path / "yitong.log",
            maxBytes=max(1, settings.log_max_mb) * 1024 * 1024,
            backupCount=max(0, settings.log_backup_count),
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        handlers.append(file_handler)

    root.handlers = handlers
