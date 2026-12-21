"""对话附件：上传、列表、删除。

附件属于用户输入：解析成文本后，回答时直接拼进当前消息，
不参与检索、也不出现在来源列表里。
"""

import logging
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    UploadFile,
    status,
)
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from yitong.api.sessions import get_own_session
from yitong.config import settings
from yitong.db.models import Attachment, User
from yitong.db.session import get_db
from yitong.rag.extract import SUPPORTED_SUFFIXES
from yitong.rag.pipeline import process_attachment
from yitong.security.dependencies import get_current_user
from yitong.usage import estimate_tokens

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/sessions/{session_id}/attachments", tags=["attachments"])


class AttachmentOut(BaseModel):
    id: int
    # 为空表示本轮待发送；有值表示已经挂在某条用户消息上，属于历史
    message_id: int | None
    filename: str
    size: int
    status: str
    error: str | None
    created_at: datetime
    # 解析完成后估算的 token 数，前端用来提示是否超出单轮预算
    tokens: int = 0


def _text_tokens(att: Attachment) -> int:
    if att.status != "done" or not att.text_path:
        return 0
    try:
        return estimate_tokens(Path(att.text_path).read_text(encoding="utf-8"))
    except OSError:
        return 0


def _to_out(att: Attachment) -> AttachmentOut:
    return AttachmentOut(
        id=att.id,
        message_id=att.message_id,
        filename=att.filename,
        size=att.size,
        status=att.status,
        error=att.error,
        created_at=att.created_at,
        tokens=_text_tokens(att),
    )


@router.get("", response_model=list[AttachmentOut])
def list_attachments(
    session_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AttachmentOut]:
    get_own_session(session_id, current_user, db)
    rows = db.scalars(
        select(Attachment).where(Attachment.session_id == session_id).order_by(Attachment.id.asc())
    ).all()
    return [_to_out(row) for row in rows]


@router.post("", response_model=AttachmentOut, status_code=status.HTTP_201_CREATED)
async def upload_attachment(
    session_id: int,
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    file: Annotated[UploadFile, File(description="对话附件")],
) -> AttachmentOut:
    """保存文件后立刻返回，切片与向量化放到后台任务里做。"""
    get_own_session(session_id, current_user, db)

    filename = Path(file.filename or "未命名").name
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="只支持 PDF、Word、Markdown、TXT",
        )

    data = await file.read()
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="空文件")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"超过 {settings.max_upload_mb} MB",
        )

    att = Attachment(
        session_id=session_id,
        user_id=current_user.id,
        filename=filename,
        stored_path="",
        size=len(data),
        status="pending",
    )
    db.add(att)
    db.flush()

    target = Path(settings.upload_dir) / "attachments" / f"{att.id}{suffix}"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    att.stored_path = str(target)
    db.commit()
    db.refresh(att)

    background_tasks.add_task(process_attachment, att.id)
    return _to_out(att)


@router.delete("/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_attachment(
    session_id: int,
    attachment_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    get_own_session(session_id, current_user, db)

    att = db.get(Attachment, attachment_id)
    if att is None or att.session_id != session_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="附件不存在")

    Path(att.stored_path).unlink(missing_ok=True)
    db.delete(att)
    db.commit()
