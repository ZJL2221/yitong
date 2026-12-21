"""会话接口：列表、新建、重命名、置顶、删除、读取消息。"""

import json
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from yitong.db.models import Attachment, ChatSession, Message, User
from yitong.db.session import get_db
from yitong.security.dependencies import get_current_user

router = APIRouter(prefix="/sessions", tags=["sessions"])


class SessionCreate(BaseModel):
    title: str = Field(default="新会话", max_length=200)


class SessionUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    is_pinned: bool | None = None


class SessionOut(BaseModel):
    id: int
    title: str
    is_pinned: bool
    created_at: str
    updated_at: str
    # 搜索命中在消息内容里时，带上命中的那句话，前端用来解释为什么匹配
    match: str | None = None


class SourceOut(BaseModel):
    """一条参考来源：知识库片段或联网搜索结果。"""

    type: Literal["local", "web"]
    title: str
    url: str | None = None
    snippet: str | None = None
    score: float | None = None
    # 命中片段前后各一段原文，帮助理解上下文；联网来源没有
    before: str | None = None
    after: str | None = None


class MessageAttachmentOut(BaseModel):
    id: int
    filename: str
    size: int


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    sources: list[SourceOut] = Field(default_factory=list)
    # 已发送附件，属于这条消息的一部分
    attachments: list[MessageAttachmentOut] = Field(default_factory=list)
    created_at: str


def _to_out(session: ChatSession, match: str | None = None) -> SessionOut:
    return SessionOut(
        id=session.id,
        title=session.title,
        is_pinned=session.is_pinned,
        created_at=session.created_at.isoformat(),
        updated_at=session.updated_at.isoformat(),
        match=match,
    )


def get_own_session(session_id: int, user: User, db: Session) -> ChatSession:
    """取会话并校验归属：别人的会话一律当作不存在。"""
    session = db.get(ChatSession, session_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    return session


@router.get("", response_model=list[SessionOut])
def list_sessions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> list[SessionOut]:
    """置顶优先，其次按更新时间倒序。

    带 q 时按标题或消息正文匹配：标题命中的会话排前面，
    正文命中的会附上命中的那句话，方便判断是不是要找的记录。
    """
    stmt = (
        select(ChatSession)
        .where(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.is_pinned.desc(), ChatSession.updated_at.desc())
    )

    keyword = (q or "").strip()
    if not keyword:
        return [_to_out(s) for s in db.scalars(stmt).all()]

    pattern = f"%{keyword}%"
    content_hits = (
        select(Message.session_id)
        .where(Message.content.ilike(pattern))
        .distinct()
    )
    stmt = stmt.where(
        or_(ChatSession.title.ilike(pattern), ChatSession.id.in_(content_hits))
    )
    rows = list(db.scalars(stmt).all())
    if not rows:
        return []

    # 每个会话取最新的一条命中消息作为说明；标题命中的不再重复展示正文
    snippets: dict[int, str] = {}
    for session_id, content in db.execute(
        select(Message.session_id, Message.content)
        .where(
            Message.session_id.in_([row.id for row in rows]),
            Message.content.ilike(pattern),
        )
        .order_by(Message.id.desc())
    ).all():
        snippets.setdefault(session_id, _snippet(content, keyword))

    title_hit_ids = {row.id for row in rows if keyword.lower() in row.title.lower()}
    ordered = [
        *(row for row in rows if row.id in title_hit_ids),
        *(row for row in rows if row.id not in title_hit_ids),
    ]
    return [
        _to_out(row, None if row.id in title_hit_ids else snippets.get(row.id))
        for row in ordered
    ]


def _snippet(content: str, keyword: str, radius: int = 28) -> str:
    """截取命中位置前后的一小段，前端直接显示这一行。"""
    text = " ".join((content or "").split())
    index = text.lower().find(keyword.lower())
    if index < 0:
        return text[: radius * 2]
    start = max(0, index - radius)
    end = min(len(text), index + len(keyword) + radius)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    return f"{prefix}{text[start:end]}{suffix}"


@router.post("", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def create_session(
    payload: SessionCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SessionOut:
    session = ChatSession(user_id=current_user.id, title=payload.title or "新会话")
    db.add(session)
    db.commit()
    db.refresh(session)
    return _to_out(session)


@router.patch("/{session_id}", response_model=SessionOut)
def update_session(
    session_id: int,
    payload: SessionUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SessionOut:
    session = get_own_session(session_id, current_user, db)

    if payload.title is not None:
        session.title = payload.title
    if payload.is_pinned is not None:
        session.is_pinned = payload.is_pinned

    db.commit()
    db.refresh(session)
    return _to_out(session)


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    session_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    session = get_own_session(session_id, current_user, db)

    # 会话删掉后附件没人能再访问，文件一起清理，避免占空间
    attachments = db.scalars(
        select(Attachment).where(Attachment.session_id == session_id)
    ).all()
    for att in attachments:
        Path(att.stored_path).unlink(missing_ok=True)

    db.delete(session)
    db.commit()


def _parse_sources(raw: str | None) -> list[SourceOut]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
        if not isinstance(data, list):
            return []
        return [SourceOut(**item) for item in data if isinstance(item, dict)]
    except (json.JSONDecodeError, TypeError, ValueError):
        return []


@router.get("/{session_id}/messages", response_model=list[MessageOut])
def list_messages(
    session_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[MessageOut]:
    get_own_session(session_id, current_user, db)

    stmt = (
        select(Message)
        .where(Message.session_id == session_id)
        .order_by(Message.id.asc())
    )
    messages = list(db.scalars(stmt).all())

    attachments_by_message: dict[int, list[MessageAttachmentOut]] = {}
    if messages:
        rows = db.scalars(
            select(Attachment)
            .where(Attachment.message_id.in_([m.id for m in messages]))
            .order_by(Attachment.id.asc())
        ).all()
        for att in rows:
            if att.message_id is None:
                continue
            attachments_by_message.setdefault(att.message_id, []).append(
                MessageAttachmentOut(id=att.id, filename=att.filename, size=att.size)
            )

    return [
        MessageOut(
            id=m.id,
            role=m.role,
            content=m.content,
            sources=_parse_sources(m.sources),
            attachments=attachments_by_message.get(m.id, []),
            created_at=m.created_at.isoformat(),
        )
        for m in messages
    ]


def _delete_message_attachments(db: Session, message_ids: list[int]) -> None:
    """删除消息时一起清掉挂在它上面的附件与磁盘文件。"""
    if not message_ids:
        return
    rows = db.scalars(
        select(Attachment).where(Attachment.message_id.in_(message_ids))
    ).all()
    for att in rows:
        for raw in (att.stored_path, att.text_path):
            if raw:
                Path(raw).unlink(missing_ok=True)
    # 显式删除：SQLite 测试库不强制外键，不能只靠 ON DELETE CASCADE
    db.execute(delete(Attachment).where(Attachment.message_id.in_(message_ids)))


@router.delete("/{session_id}/messages/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_message(
    session_id: int,
    message_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    mode: Literal["pair", "from"] = "pair",
) -> None:
    """删除消息。

    pair：删除提问和它对应的回答（删的是回答时只删这一条）；
    from：从这条开始，把它和后面的对话全部删掉，用于「从这里重试」。
    """
    get_own_session(session_id, current_user, db)

    message = db.get(Message, message_id)
    if message is None or message.session_id != session_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="消息不存在")

    if mode == "from":
        ids = list(
            db.scalars(
                select(Message.id).where(
                    Message.session_id == session_id,
                    Message.id >= message_id,
                )
            ).all()
        )
    else:
        ids = [message.id]
        if message.role == "user":
            # 同一个提问后面紧跟的回答一起删掉
            answer_id = db.scalar(
                select(Message.id)
                .where(
                    Message.session_id == session_id,
                    Message.id > message_id,
                    Message.role == "assistant",
                )
                .order_by(Message.id.asc())
                .limit(1)
            )
            if answer_id is not None:
                ids.append(answer_id)

    _delete_message_attachments(db, ids)
    db.execute(delete(Message).where(Message.id.in_(ids)))
    db.commit()
