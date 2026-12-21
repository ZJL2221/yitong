"""文档管理：上传、状态查询、失败重试。仅管理员可用。"""

import io
import json
import logging
import mimetypes
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from yitong.audit import write_audit
from yitong.config import settings
from yitong.db.models import Document, RagSettings, User
from yitong.db.session import get_db
from yitong.rag.extract import SUPPORTED_SUFFIXES
from yitong.rag.pipeline import process_batch
from yitong.rag.reindex import start_rebuild
from yitong.rag.settings import read_runtime
from yitong.rag.store import delete_document_chunks
from yitong.security.dependencies import require_admin

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin/documents", tags=["admin"])


class DocumentOut(BaseModel):
    id: int
    batch_id: str
    filename: str
    rel_path: str
    size: int
    status: str
    chunk_count: int
    error: str | None
    created_at: datetime


class BatchOut(BaseModel):
    batch_id: str
    total: int
    done: int
    failed: int
    processing: int


class DocumentListOut(BaseModel):
    total_done: int
    documents: list[DocumentOut]
    batch: BatchOut | None


class SkippedOut(BaseModel):
    name: str
    reason: str


class UploadResult(BaseModel):
    created: int
    batch_id: str
    skipped: list[SkippedOut]


def _ensure_index_ready(db: Session) -> None:
    """重建中或配置与索引不一致时，不允许上传/重试文档。"""
    row = db.get(RagSettings, 1)
    if row is not None and row.reindex_status == "running":
        raise HTTPException(status_code=409, detail="正在重建索引，请完成后再操作")

    runtime = read_runtime(db)
    if not runtime.enabled:
        raise HTTPException(status_code=409, detail="RAG 检索已关闭，请先在文档检索设置里开启")
    if not runtime.embedding.model:
        raise HTTPException(
            status_code=409, detail="还没有选择向量模型，请先在文档检索设置里添加并选择"
        )
    if runtime.needs_reindex:
        raise HTTPException(status_code=409, detail="检索配置已修改，请先重建索引")


def _to_out(doc: Document) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        batch_id=doc.batch_id,
        filename=doc.filename,
        rel_path=doc.rel_path,
        size=doc.size,
        status=doc.status,
        chunk_count=doc.chunk_count,
        error=doc.error,
        created_at=doc.created_at,
    )


def _clean_rel_path(raw: str, fallback: str) -> str:
    """统一分隔符，去掉空段和 ..，防止写到上传目录外面。"""
    parts = [p for p in raw.replace("\\", "/").split("/") if p not in ("", ".", "..")]
    if not parts:
        parts = [fallback]
    return "/".join(parts)[:900]


@router.get("", response_model=DocumentListOut)
def list_documents(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> DocumentListOut:
    docs = db.scalars(
        select(Document)
        .where(Document.deleted_at.is_(None))
        .order_by(Document.rel_path.asc())
    ).all()
    total_done = sum(1 for d in docs if d.status == "done")

    newest = db.scalar(
        select(Document.batch_id)
        .where(Document.deleted_at.is_(None))
        .order_by(Document.created_at.desc(), Document.id.desc())
        .limit(1)
    )
    batch: BatchOut | None = None
    if newest:
        current = [d for d in docs if d.batch_id == newest]
        batch = BatchOut(
            batch_id=newest,
            total=len(current),
            done=sum(1 for d in current if d.status == "done"),
            failed=sum(1 for d in current if d.status == "failed"),
            processing=sum(1 for d in current if d.status in ("pending", "processing")),
        )

    return DocumentListOut(
        total_done=total_done,
        documents=[_to_out(d) for d in docs],
        batch=batch,
    )


@router.post("", response_model=UploadResult)
async def upload_documents(
    background_tasks: BackgroundTasks,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    files: Annotated[list[UploadFile], File(description="一个或多个文件")],
    paths: Annotated[str, Form(description="JSON 数组，与 files 一一对应")] = "[]",
) -> UploadResult:
    """保存文件并登记为 pending，响应返回后由后台任务逐个向量化。

    路径用 JSON 字符串而不是重复表单字段：前端 FormData 方便，测试客户端也好构造。
    """
    if not files:
        raise HTTPException(status_code=400, detail="没有收到文件")

    _ensure_index_ready(db)

    try:
        path_list = json.loads(paths)
    except json.JSONDecodeError:
        path_list = []
    if not isinstance(path_list, list):
        path_list = []

    batch_id = uuid.uuid4().hex
    max_bytes = settings.max_upload_mb * 1024 * 1024
    accepted: dict[str, tuple[str, bytes]] = {}
    skipped: list[SkippedOut] = []

    for index, upload in enumerate(files):
        raw_path = path_list[index] if index < len(path_list) and path_list[index] else upload.filename or "未命名"
        rel_path = _clean_rel_path(raw_path, upload.filename or "未命名")
        suffix = Path(rel_path).suffix.lower()
        data = await upload.read()

        if suffix not in SUPPORTED_SUFFIXES:
            skipped.append(SkippedOut(name=rel_path, reason="不支持的文件类型"))
            continue
        if not data:
            skipped.append(SkippedOut(name=rel_path, reason="空文件"))
            continue
        if len(data) > max_bytes:
            skipped.append(SkippedOut(name=rel_path, reason=f"超过 {settings.max_upload_mb} MB"))
            continue

        accepted[rel_path] = (upload.filename or rel_path, data)

    created_ids: list[int] = []

    for rel_path, (filename, data) in accepted.items():
        old = db.scalar(select(Document).where(Document.rel_path == rel_path))
        if old is not None:
            # 同一路径重传：旧切片和旧文件都清掉，避免残留
            try:
                delete_document_chunks(old.id)
            except Exception as exc:  # 切片清不掉不阻塞新文件入库
                logger.warning("清理旧切片失败（doc %s）：%s", old.id, exc)
            if old.stored_path:
                Path(old.stored_path).unlink(missing_ok=True)
            db.delete(old)
            db.flush()

        doc = Document(
            batch_id=batch_id,
            filename=Path(rel_path).name or filename,
            rel_path=rel_path,
            stored_path="",
            size=len(data),
            status="pending",
        )
        db.add(doc)
        db.flush()

        target = Path(settings.upload_dir) / f"{doc.id}{Path(rel_path).suffix.lower()}"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        doc.stored_path = str(target)
        created_ids.append(doc.id)

    if created_ids:
        write_audit(
            db,
            admin,
            "document.upload",
            target_type="document",
            detail={"count": len(created_ids), "batch_id": batch_id},
            request=request,
        )
    db.commit()

    if created_ids:
        background_tasks.add_task(process_batch, created_ids)

    return UploadResult(created=len(created_ids), batch_id=batch_id, skipped=skipped)


@router.post("/reindex", status_code=status.HTTP_202_ACCEPTED)
def reindex_documents(
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """按当前向量模型与切片参数重建全部文档的索引。"""
    runtime = read_runtime(db)
    if not runtime.enabled:
        raise HTTPException(status_code=409, detail="RAG 检索已关闭，请先开启后再重建索引")
    if not runtime.embedding.model:
        raise HTTPException(
            status_code=409, detail="还没有选择向量模型，请先在文档检索设置里添加并选择"
        )
    if not start_rebuild():
        raise HTTPException(status_code=409, detail="索引重建已在运行")

    write_audit(
        db,
        admin,
        "document.reindex",
        target_type="settings",
        detail={},
        request=request,
    )
    db.commit()
    return {"status": "running"}


@router.post("/{doc_id}/retry", response_model=DocumentOut)
def retry_document(
    doc_id: int,
    background_tasks: BackgroundTasks,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> DocumentOut:
    _ensure_index_ready(db)
    doc = db.get(Document, doc_id)
    if doc is None or doc.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文档不存在")

    if doc.status not in ("pending", "processing"):
        doc.status = "pending"
        doc.error = None
        doc.chunk_count = 0
        write_audit(
            db,
            admin,
            "document.retry",
            target_type="document",
            target_id=doc.id,
            detail={"filename": doc.filename},
            request=request,
        )
        db.commit()
        db.refresh(doc)
        background_tasks.add_task(process_batch, [doc.id])

    return _to_out(doc)


class FolderRequest(BaseModel):
    path: str


def _soft_delete(doc: Document) -> None:
    """只标记删除并删掉原文件，保留 chunks：检索暂时不受影响。"""
    doc.deleted_at = datetime.now(UTC)
    if doc.stored_path:
        Path(doc.stored_path).unlink(missing_ok=True)


def _folder_condition(prefix: str):
    return or_(
        Document.rel_path == prefix,
        Document.rel_path.like(f"{prefix}/%"),
    )


@router.delete("/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    doc_id: int,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    doc = db.get(Document, doc_id)
    if doc is None or doc.deleted_at is not None:
        raise HTTPException(status_code=404, detail="文档不存在")

    _soft_delete(doc)
    write_audit(
        db,
        admin,
        "document.delete",
        target_type="document",
        target_id=doc.id,
        detail={"filename": doc.filename, "rel_path": doc.rel_path},
        request=request,
    )
    db.commit()


@router.post("/delete-folder")
def delete_folder(
    payload: FolderRequest,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, int]:
    prefix = payload.path.strip().strip("/")
    if not prefix:
        raise HTTPException(status_code=400, detail="文件夹路径不能为空")

    docs = db.scalars(
        select(Document).where(
            Document.deleted_at.is_(None),
            _folder_condition(prefix),
        )
    ).all()
    for doc in docs:
        _soft_delete(doc)

    write_audit(
        db,
        admin,
        "document.delete_folder",
        target_type="document",
        detail={"path": prefix, "count": len(docs)},
        request=request,
    )
    db.commit()
    return {"deleted": len(docs)}


@router.get("/export")
def export_folder(
    path: str,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    prefix = path.strip().strip("/")
    if not prefix:
        raise HTTPException(status_code=400, detail="文件夹路径不能为空")

    docs = db.scalars(
        select(Document).where(
            Document.deleted_at.is_(None),
            _folder_condition(prefix),
        )
    ).all()
    files = [
        (doc, Path(doc.stored_path))
        for doc in docs
        if doc.stored_path and Path(doc.stored_path).is_file()
    ]
    if not files:
        raise HTTPException(status_code=404, detail="文件夹里没有可导出的文件")

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for doc, file_path in files:
            arcname = (
                doc.rel_path[len(prefix) + 1 :]
                if doc.rel_path.startswith(prefix + "/")
                else doc.filename
            )
            archive.write(file_path, arcname)

    name = f"{prefix.rsplit('/', 1)[-1]}.zip"
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@router.get("/{doc_id}/export")
def export_document(
    doc_id: int,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> FileResponse:
    doc = db.get(Document, doc_id)
    if doc is None or doc.deleted_at is not None:
        raise HTTPException(status_code=404, detail="文档不存在")

    file_path = Path(doc.stored_path) if doc.stored_path else None
    if file_path is None or not file_path.is_file():
        raise HTTPException(status_code=404, detail="原文件不存在")

    media_type = mimetypes.guess_type(doc.filename)[0] or "application/octet-stream"
    return FileResponse(file_path, media_type=media_type, filename=doc.filename)
