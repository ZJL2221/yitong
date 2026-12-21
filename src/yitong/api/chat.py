"""聊天接口：按会话保存消息，使用全局默认模型，并接入 RAG 与联网搜索。

上下文拼装在 chat_prompt，工具协议在 chat_tools；这个模块只保留请求流程。
"""

import json
import logging
import time
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from yitong.api.chat_prompt import (
    _compose_input,
    _load_current_attachments,
    sanitize_citations,
)
from yitong.api.chat_tools import TOOL_UNAVAILABLE_MESSAGE, _plan_with_tools
from yitong.api.context_settings import read_row as read_context_settings
from yitong.api.quotas import read_row as read_quota_settings
from yitong.api.sessions import SourceOut, get_own_session
from yitong.db.models import (
    ChatSession,
    Message,
    ModelCatalog,
    ModelProvider,
    User,
    UserSettings,
)
from yitong.db.session import get_db
from yitong.provider.factory import create_chat_model
from yitong.provider.schema import ModelConfig
from yitong.rag.settings import read_runtime as read_rag_runtime
from yitong.rate_limit import check as check_rate_limit
from yitong.security.crypto import decrypt_secret
from yitong.security.dependencies import get_current_user
from yitong.security.events import record_event
from yitong.security.guard import (
    INJECTION_REFUSAL_MESSAGE,
    LEAK_REFUSAL_MESSAGE,
    detect_injection,
    finalize_answer,
    normalize_input,
    should_refuse,
)
from yitong.usage import (
    add_user_tokens,
    estimate_tokens,
    extract_tokens,
    get_site_tokens,
    get_user_tokens,
    today_key,
)

router = APIRouter(tags=["chat"])

logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    # 这里只是硬上限；真正的长度限制由管理员「上下文管理」配置决定
    message: str = Field(..., min_length=1, max_length=100000)
    session_id: int | None = None
    web_search: bool = False
    # 本轮要发送的附件；不传就不带任何附件，历史里的附件走历史预算
    attachment_ids: list[int] = Field(default_factory=list)


class ChatResponse(BaseModel):
    answer: str
    provider: str
    model: str
    session_id: int
    failed: bool = False
    sources: list[SourceOut] = Field(default_factory=list)



def _config_for(db: Session, entry: ModelCatalog) -> ModelConfig:
    provider = db.get(ModelProvider, entry.provider_id)
    if provider is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="模型的供应商已不存在，请到模型管理重新选择",
        )

    return ModelConfig(
        provider=provider.preset,
        model=entry.model_name,
        base_url=provider.base_url,
        api_key=decrypt_secret(provider.api_key_encrypted) if provider.api_key_encrypted else None,
        temperature=entry.temperature,
        thinking_enabled=bool(entry.thinking_enabled),
        thinking_effort=entry.thinking_effort or "high",
    )


def resolve_default_model(db: Session, user: User | None = None) -> ModelConfig:
    """管理员可用自己选的模型，普通用户固定使用全局默认。

    普通用户没有切换模型的权限，即使库里残留旧的个人偏好也忽略。
    """
    if user is not None and user.role == "admin":
        preference = db.get(UserSettings, user.id)
        if preference is not None and preference.model_id is not None:
            entry = db.get(ModelCatalog, preference.model_id)
            if entry is not None:
                return _config_for(db, entry)

    entry = db.scalar(
        select(ModelCatalog).where(ModelCatalog.is_default.is_(True))
    )
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="管理员还没有配置默认模型",
        )

    return _config_for(db, entry)


def _check_quota(db: Session, user: User) -> str:
    """检查今日额度；管理员完全豁免。

    在模型调用和建会话之前执行，额度用尽时直接 429，
    不消耗模型 token，也不留下空会话。
    """
    day = today_key()
    if user.role == "admin":
        return day

    quota = read_quota_settings(db)
    if get_user_tokens(db, user.id, day) >= quota.user_daily_tokens:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="今日免费额度已用尽，请明天再试",
        )
    if get_site_tokens(db, day) >= quota.site_daily_tokens:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="今日免费额度已用尽，请明天再试",
        )
    return day


def _recent_history(db: Session, session: ChatSession) -> list[Message]:
    """历史消息：只取本会话已有的消息，最新的在前，后面按 token 预算截取。"""
    return list(
        db.scalars(
            select(Message)
            .where(Message.session_id == session.id)
            .order_by(Message.id.desc())
            .limit(50)
        ).all()
    )


def _open_session(request: ChatRequest, current_user: User, db: Session) -> ChatSession:
    """有 session_id 就校验归属，没有就新建一个会话。"""
    if request.session_id is not None:
        return get_own_session(request.session_id, current_user, db)

    session = ChatSession(user_id=current_user.id, title=request.message[:30])
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.post("/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ChatResponse:
    config = resolve_default_model(db, current_user)
    context_config = read_context_settings(db)
    # 知识库关闭时不再下发 campus 工具，避免模型对着「检索已关闭」反复重试
    rag_enabled = read_rag_runtime(db).enabled
    message_text = normalize_input(request.message)
    if estimate_tokens(message_text) > context_config.max_input_tokens:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"消息过长，最多 {context_config.max_input_tokens} token",
        )

    check_rate_limit(current_user.id, current_user.role)
    day = _check_quota(db, current_user)

    try:
        model = create_chat_model(
            config,
            max_tokens=context_config.max_output_tokens,
            thinking=config.thinking_enabled,
            reasoning_effort=config.thinking_effort,
        )
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    session = _open_session(request, current_user, db)
    history_rows = _recent_history(db, session)
    current_attachments = _load_current_attachments(
        db, session.id, request.attachment_ids
    )

    refuse = should_refuse(message_text)
    risky = (
        refuse
        or detect_injection(message_text)
        or any(detect_injection(text) for _att, text in current_attachments)
    )
    if risky:
        logger.warning(
            "chat.prompt_risk",
            extra={"user_id": current_user.id, "stream": False, "refuse": refuse},
        )
        record_event(
            db,
            current_user.id,
            "prompt_refused" if refuse else "prompt_risk",
            {"stream": False, "length": len(message_text)},
        )

    # 按优先级拼上下文：系统 → 长期记忆 → 当前输入 → 检索 → 历史
    model_label = f"{config.model}（{config.provider}）"
    composed = _compose_input(
        db,
        history_rows,
        message_text,
        current_attachments,
        model_label,
        risky=risky,
    )
    # 本轮附件拼进当前消息，模型会把它当作你说的话，而不是检索资料
    human_text = (
        f"{message_text}\n\n{composed.attachment_block}"
        if composed.attachment_block
        else message_text
    )

    sources: list[SourceOut] = []
    failed = False
    tokens = 0
    ai_msg = None

    plan = _plan_with_tools(
        model,
        composed.system_prompt,
        composed.history_messages,
        human_text,
        request.web_search,
        rag_enabled,
        composed.retrieval_budget,
        context_config.tool_max_rounds,
    )

    if plan is not None:
        sources = plan.sources
        if plan.answer:
            answer = plan.answer
            ai_msg = plan.ai_message
        else:
            try:
                ai_msg = model.invoke(plan.messages)
                answer = str(ai_msg.content).strip()
                if not answer:
                    raise RuntimeError("模型返回了空回答")
            except Exception as exc:
                failed = True
                sources = []
                answer = TOOL_UNAVAILABLE_MESSAGE
                logger.warning("工具回答生成失败：%s", exc)
    else:
        # 原生工具与文本协议都没能完成调用：模型服务不可用
        failed = True
        sources = []
        answer = TOOL_UNAVAILABLE_MESSAGE
        logger.warning("模型无法完成工具调用，返回服务不可用提示")

    if refuse:
        answer = INJECTION_REFUSAL_MESSAGE
        sources = []
    answer = sanitize_citations(answer, len(sources))
    answer = finalize_answer(answer, composed.system_prompt)
    if answer == LEAK_REFUSAL_MESSAGE:
        record_event(
            db,
            current_user.id,
            "prompt_leak_blocked",
            {"stream": False},
        )

    if not failed:
        # 优先用模型报告的 token；没有就按估算值兜底，保证额度不会失效
        if ai_msg is not None:
            tokens = extract_tokens(ai_msg)
        if tokens <= 0:
            tokens = sum(composed.usage.values()) + estimate_tokens(answer)

    sources_json = (
        json.dumps([source.model_dump() for source in sources], ensure_ascii=False)
        if sources
        else None
    )

    user_message = Message(session_id=session.id, role="user", content=message_text)
    db.add(user_message)
    db.flush()
    # 本轮附件挂到这条用户消息上；下一轮它们就属于历史，不再算当前附件
    for attachment, _text in current_attachments:
        attachment.message_id = user_message.id
    db.add(
        Message(
            session_id=session.id,
            role="assistant",
            content=answer,
            sources=sources_json,
        )
    )
    session.updated_at = datetime.now(UTC)
    db.commit()

    # 用量单独提交：记录失败不影响已经保存的聊天消息
    if not failed and current_user.role != "admin":
        try:
            add_user_tokens(db, current_user.id, day, tokens)
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.warning("用量记录失败：%s", exc)

    logger.info(
        "chat.completed",
        extra={
            "user_id": current_user.id,
            "tokens": tokens,
            "failed": failed,
            "context_usage": composed.usage,
            "thinking": config.thinking_enabled,
        },
    )

    return ChatResponse(
        answer=answer,
        provider=config.provider,
        model=config.model,
        session_id=session.id,
        failed=failed,
        sources=sources,
    )


def _sse(payload: dict) -> str:
    """一行一条 JSON 的 SSE 帧。"""
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _next_chunk(iterator):
    """在线程池里取下一段；用 None 表示结束。

    不能直接在线程池里抛 StopIteration：它不能在协程里传播。
    """
    try:
        return next(iterator)
    except StopIteration:
        return None


@router.post("/chat/stream")
def chat_stream(
    request: ChatRequest,
    http_request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """流式聊天：先把会话与来源推给前端，再逐段推正文。

    前置校验、检索、建会话都在开始流之前完成，出错时能正常返回 HTTP 错误；
    流开始后只能用 error 事件报告失败。
    """
    request_started = time.perf_counter()
    config = resolve_default_model(db, current_user)
    context_config = read_context_settings(db)
    rag_enabled = read_rag_runtime(db).enabled
    message_text = normalize_input(request.message)
    if estimate_tokens(message_text) > context_config.max_input_tokens:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"消息过长，最多 {context_config.max_input_tokens} token",
        )

    check_rate_limit(current_user.id, current_user.role)
    day = _check_quota(db, current_user)

    try:
        model = create_chat_model(
            config,
            max_tokens=context_config.max_output_tokens,
            thinking=config.thinking_enabled,
            reasoning_effort=config.thinking_effort,
        )
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    session = _open_session(request, current_user, db)
    history_rows = _recent_history(db, session)
    current_attachments = _load_current_attachments(
        db, session.id, request.attachment_ids
    )

    refuse = should_refuse(message_text)
    risky = (
        refuse
        or detect_injection(message_text)
        or any(detect_injection(text) for _att, text in current_attachments)
    )
    if risky:
        logger.warning(
            "chat.prompt_risk",
            extra={"user_id": current_user.id, "stream": True, "refuse": refuse},
        )
        record_event(
            db,
            current_user.id,
            "prompt_refused" if refuse else "prompt_risk",
            {"stream": True, "length": len(message_text)},
        )

    model_label = f"{config.model}（{config.provider}）"
    composed = _compose_input(
        db,
        history_rows,
        message_text,
        current_attachments,
        model_label,
        risky=risky,
    )
    human_text = (
        f"{message_text}\n\n{composed.attachment_block}"
        if composed.attachment_block
        else message_text
    )

    plan = _plan_with_tools(
        model,
        composed.system_prompt,
        composed.history_messages,
        human_text,
        request.web_search,
        rag_enabled,
        composed.retrieval_budget,
        context_config.tool_max_rounds,
    )

    if plan is None:
        # 原生工具与文本协议都没能完成调用：模型服务不可用
        plan_failed = True
        sources = []
        stream_messages = []
        precomputed_answer = TOOL_UNAVAILABLE_MESSAGE
    else:
        plan_failed = False
        sources = plan.sources
        stream_messages = plan.messages
        precomputed_answer = finalize_answer(
            sanitize_citations(plan.answer, len(sources)),
            composed.system_prompt,
        )

    if refuse:
        # 高置信度破甲：不展示模型输出，统一固定拒绝
        sources = []
        plan_failed = False
        precomputed_answer = INJECTION_REFUSAL_MESSAGE

    session_id = session.id
    user_id = current_user.id
    is_admin = current_user.role == "admin"
    sources_payload = [source.model_dump() for source in sources]
    sources_json = (
        json.dumps(sources_payload, ensure_ascii=False) if sources_payload else None
    )
    meta = {
        "type": "meta",
        "session_id": session_id,
        "provider": config.provider,
        "model": config.model,
        "sources": sources_payload,
        # 本轮附件是否因为预算被截断，前端据此提示用户
        "attachment_truncated": composed.attachment_truncated,
    }

    async def generate():
        answer = ""
        failed = plan_failed
        tokens = 0
        saved = False
        stopped = False
        streamed = False
        # 疑似破甲时先完整生成再过滤，避免把不该出现的内容边生成边推给前端
        buffer_output = risky
        # 从请求进入到第一个正文片段的耗时，包含工具检索阶段
        first_token_ms: float | None = None

        def mark_first_token() -> None:
            nonlocal first_token_ms
            if first_token_ms is None:
                first_token_ms = round((time.perf_counter() - request_started) * 1000, 1)

        def save() -> None:
            """落库：正常结束和客户端断开都走这里，保证记录不丢。"""
            nonlocal saved
            if saved:
                return
            saved = True

            text = finalize_answer(
                sanitize_citations(
                    answer.strip() or "模型服务暂时不可用，请稍后再试。",
                    len(sources),
                ),
                composed.system_prompt,
            )
            if text == LEAK_REFUSAL_MESSAGE:
                record_event(
                    db,
                    user_id,
                    "prompt_leak_blocked",
                    {"stream": True},
                )
            try:
                user_message = Message(
                    session_id=session_id, role="user", content=message_text
                )
                db.add(user_message)
                db.flush()
                # 本轮附件挂到用户消息上，下一轮进入历史预算
                for attachment, _text in current_attachments:
                    attachment.message_id = user_message.id
                db.add(
                    Message(
                        session_id=session_id,
                        role="assistant",
                        content=text,
                        sources=sources_json,
                    )
                )
                owner = db.get(ChatSession, session_id)
                if owner is not None:
                    owner.updated_at = datetime.now(UTC)
                db.commit()

                if not failed and not is_admin and tokens > 0:
                    add_user_tokens(db, user_id, day, tokens)
                    db.commit()
            except Exception as exc:
                db.rollback()
                logger.warning("流式聊天落库失败：%s", exc)

        try:
            yield _sse(meta)

            try:
                last_chunk = None
                if precomputed_answer:
                    # 工具阶段模型已经给出回答：直接推给前端，不再多调一次
                    answer = precomputed_answer
                    mark_first_token()
                    if plan_failed:
                        yield _sse({"type": "error", "message": precomputed_answer})
                    else:
                        streamed = True
                        yield _sse({"type": "delta", "text": precomputed_answer})
                else:
                    stream = iter(model.stream(stream_messages))
                    while True:
                        chunk = await run_in_threadpool(_next_chunk, stream)
                        if chunk is None:
                            break
                        # 用户点了「停止」：前端断开连接，这里尽快收尾
                        if await http_request.is_disconnected():
                            stopped = True
                            break

                        last_chunk = chunk
                        text = str(getattr(chunk, "content", "") or "")
                        if text:
                            mark_first_token()
                            answer += text
                            if not buffer_output:
                                streamed = True
                                yield _sse({"type": "delta", "text": text})

                if refuse:
                    answer = INJECTION_REFUSAL_MESSAGE
                if answer:
                    answer = finalize_answer(answer, composed.system_prompt)
                if buffer_output and not streamed and not stopped and not failed:
                    if answer.strip():
                        yield _sse({"type": "delta", "text": answer})

                if not stopped and not answer.strip():
                    raise RuntimeError("模型返回了空回答")
                if not stopped and last_chunk is not None:
                    tokens = extract_tokens(last_chunk)
            except Exception as exc:
                failed = True
                logger.warning("流式模型调用失败：%s", exc)
                yield _sse(
                    {"type": "error", "message": "模型服务暂时不可用，请稍后再试。"}
                )

            if not plan_failed and tokens <= 0:
                tokens = sum(composed.usage.values()) + estimate_tokens(answer)

            save()
            logger.info(
                "chat.completed",
                extra={
                    "user_id": user_id,
                    "tokens": tokens,
                    "failed": failed,
                    "stream": True,
                    "stopped": stopped,
                    "first_token_ms": first_token_ms,
                    "tool_rounds": plan.rounds if plan is not None else 0,
                    "context_usage": composed.usage,
                    "thinking": config.thinking_enabled,
                },
            )
            if not stopped:
                yield _sse({"type": "done", "tokens": tokens, "failed": failed})
        finally:
            # 客户端中途断开时不会走到 done，这里补一次，尽量保住已生成的内容
            if not plan_failed and tokens <= 0 and answer.strip():
                tokens = sum(composed.usage.values()) + estimate_tokens(answer)
            save()

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
