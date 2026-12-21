"""FastAPI 入口：健康检查、聊天、模型列表与数据库初始化。"""

import logging
import threading
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .api.admin_mcp import router as admin_mcp_router
from .api.admin_models import router as admin_models_router
from .api.admin_security import router as admin_security_router
from .api.admin_users import router as admin_users_router
from .api.agent_settings import router as agent_settings_router
from .api.attachments import router as attachments_router
from .api.auth import router as auth_router
from .api.chat import router as chat_router
from .api.context_settings import router as context_settings_router
from .api.documents import router as documents_router
from .api.limits import router as limits_router
from .api.models import router as models_router
from .api.quotas import router as quotas_router
from .api.rag_settings import router as rag_settings_router
from .api.retrieval_models import router as retrieval_models_router
from .api.sessions import router as sessions_router
from .api.settings import router as settings_router
from .config import settings
from .db.session import SessionLocal
from .logging_config import configure_logging, request_id_var
from .rag.pipeline import process_batch, resume_unfinished
from .rag.reindex import reset_stale_reindex
from .security.events import prune_events

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动时只做运行期准备；表结构由 Alembic 管理。

    部署或本地启动前先执行：uv run alembic upgrade head
    """
    # 上次退出时还在重建索引的话，标记失败，避免一直显示「进行中」
    reset_stale_reindex()

    # 超过保留期的安全事件先清一次
    prune_security_events()

    # 长期不重启的部署也要清理，所以再起一个每天跑一次的守护线程
    if settings.security_event_retention_days > 0:
        threading.Thread(target=_prune_security_events_daily, daemon=True).start()

    # 上次退出时还在处理中的文档，重新排队，从断点接着做
    leftover = resume_unfinished()
    if leftover:
        threading.Thread(target=process_batch, args=(leftover,), daemon=True).start()

    yield


def prune_security_events() -> None:
    """删掉超过保留期的安全事件；保留天数配成 0 表示永久保留。"""
    try:
        with SessionLocal() as db:
            removed = prune_events(db, settings.security_event_retention_days)
    except Exception as exc:  # 清理失败不该影响启动
        logger.warning("清理安全事件失败：%s", exc)
        return
    if removed:
        logger.info("已清理过期安全事件 %s 条", removed)


def _prune_security_events_daily() -> None:
    """每天清一次；用守护线程而不是定时框架，少一个依赖。"""
    while True:
        time.sleep(24 * 3600)
        prune_security_events()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

# 前后端同源部署不需要 CORS；跨域时用 YITONG_CORS_ORIGINS 显式列出来源
if settings.cors_origin_list:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.middleware("http")
async def request_logging(request: Request, call_next):
    """给每个请求生成 ID，并记录方法、路径、状态码和耗时。"""
    request_id = uuid4().hex[:12]
    token = request_id_var.set(request_id)
    started = time.perf_counter()

    try:
        response = await call_next(request)
    except Exception:
        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        logger.exception(
            "request.failed",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": 500,
                "duration_ms": duration_ms,
            },
        )
        request_id_var.reset(token)
        raise

    duration_ms = round((time.perf_counter() - started) * 1000, 1)
    logger.info(
        "request.completed",
        extra={
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "duration_ms": duration_ms,
        },
    )
    response.headers["X-Request-ID"] = request_id
    request_id_var.reset(token)
    return response


app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(models_router)
app.include_router(sessions_router)
app.include_router(attachments_router)
app.include_router(settings_router)
app.include_router(admin_models_router)
app.include_router(admin_mcp_router)
app.include_router(admin_security_router)
app.include_router(admin_users_router)
app.include_router(rag_settings_router)
app.include_router(retrieval_models_router)
app.include_router(documents_router)
app.include_router(agent_settings_router)
app.include_router(quotas_router)
app.include_router(context_settings_router)
app.include_router(limits_router)


@app.get("/health")
def health() -> dict[str, str]:
    """健康检查：部署平台和 Docker 用它判断服务是否活着。"""
    return {"status": "ok", "app": settings.app_name, "env": settings.env}


def main() -> None:
    """`uv run yitong` 的入口，启动本地开发服务器。"""
    import uvicorn

    uvicorn.run("yitong.main:app", host="127.0.0.1", port=8000, reload=True)
