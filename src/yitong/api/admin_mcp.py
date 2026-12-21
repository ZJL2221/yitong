"""MCP 服务管理：管理员面板的增删改查、测试连接与工具同步。"""

import json
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from yitong.audit import write_audit
from yitong.db.models import McpServer, McpTool, User
from yitong.db.session import get_db
from yitong.mcp_client import McpError, call_tool_json, list_tools, validate_mcp_url
from yitong.security.crypto import decrypt_secret, encrypt_secret, mask_secret
from yitong.security.dependencies import require_admin

router = APIRouter(prefix="/admin/mcp-servers", tags=["admin"])


class McpServerCreate(BaseModel):
    name: str = Field(default="MCP 服务", max_length=100)
    base_url: str = Field(..., max_length=500)
    # 无鉴权的 MCP 可以留空
    api_key: str = Field(default="", max_length=500)
    enabled: bool = True
    timeout_seconds: int = Field(default=20, ge=5, le=120)


class McpServerUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    base_url: str | None = Field(default=None, max_length=500)
    # 留空表示不修改
    api_key: str | None = Field(default=None, max_length=500)
    enabled: bool | None = None
    timeout_seconds: int | None = Field(default=None, ge=5, le=120)


class McpTestRequest(BaseModel):
    base_url: str = Field(..., max_length=500)
    api_key: str = Field(..., max_length=500)
    timeout_seconds: int = Field(default=20, ge=5, le=120)


class McpToolOut(BaseModel):
    id: int
    name: str
    description: str | None
    enabled: bool


class McpServerOut(BaseModel):
    id: int
    name: str
    base_url: str
    api_key_masked: str | None
    enabled: bool
    timeout_seconds: int
    last_status: str
    last_error: str | None
    last_checked_at: str | None
    tool_count: int


class McpTestOut(BaseModel):
    ok: bool
    tools: list[str] = Field(default_factory=list)
    message: str = ""


def _validate(raw: str) -> str:
    try:
        return validate_mcp_url(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _to_out(row: McpServer, tool_count: int = 0) -> McpServerOut:
    plain = decrypt_secret(row.api_key_encrypted) if row.api_key_encrypted else None
    return McpServerOut(
        id=row.id,
        name=row.name,
        base_url=row.base_url,
        api_key_masked=mask_secret(plain),
        enabled=bool(row.enabled),
        timeout_seconds=row.timeout_seconds,
        last_status=row.last_status,
        last_error=row.last_error,
        last_checked_at=row.last_checked_at.isoformat() if row.last_checked_at else None,
        tool_count=tool_count,
    )


def _tool_count(db: Session, server_id: int) -> int:
    return len(
        db.scalars(select(McpTool.id).where(McpTool.server_id == server_id)).all()
    )


def _probe_search(
    base_url: str,
    api_key: str,
    timeout: float,
    tools: list[dict],
) -> None:
    """测试连接时顺带跑一次最小搜索，验证 Key 真的可用。"""
    for tool in tools:
        name = str(tool.get("name") or "")
        if "search" not in name.lower():
            continue
        schema = tool.get("input_schema") or {}
        if "query" not in (schema.get("properties") or {}):
            continue
        call_tool_json(
            base_url,
            api_key,
            name,
            {"query": "重庆移通学院", "max_results": 1},
            timeout,
        )
        return


def _find(db: Session, server_id: int) -> McpServer:
    row = db.get(McpServer, server_id)
    if row is None:
        raise HTTPException(status_code=404, detail="MCP 服务不存在")
    return row


@router.get("", response_model=list[McpServerOut])
def list_servers(
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[McpServerOut]:
    rows = db.scalars(select(McpServer).order_by(McpServer.id.asc())).all()
    return [_to_out(row, _tool_count(db, row.id)) for row in rows]


@router.post("", response_model=McpServerOut)
def create_server(
    payload: McpServerCreate,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> McpServerOut:
    base_url = _validate(payload.base_url)
    row = McpServer(
        name=payload.name.strip() or "MCP 服务",
        base_url=base_url,
        api_key_encrypted=encrypt_secret(payload.api_key.strip()),
        enabled=payload.enabled,
        timeout_seconds=payload.timeout_seconds,
    )
    db.add(row)
    db.flush()
    write_audit(
        db,
        admin,
        "mcp.create",
        target_type="mcp_server",
        target_id=row.id,
        detail={"name": row.name, "base_url": base_url},
        request=request,
    )
    db.commit()
    db.refresh(row)
    return _to_out(row)


@router.put("/{server_id}", response_model=McpServerOut)
def update_server(
    server_id: int,
    payload: McpServerUpdate,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> McpServerOut:
    row = _find(db, server_id)

    if payload.name is not None:
        row.name = payload.name.strip() or row.name
    if payload.base_url is not None:
        row.base_url = _validate(payload.base_url)
    if payload.api_key is not None and payload.api_key.strip():
        row.api_key_encrypted = encrypt_secret(payload.api_key.strip())
    if payload.enabled is not None:
        row.enabled = payload.enabled
    if payload.timeout_seconds is not None:
        row.timeout_seconds = payload.timeout_seconds

    write_audit(
        db,
        admin,
        "mcp.update",
        target_type="mcp_server",
        target_id=row.id,
        detail={"fields": sorted(payload.model_dump(exclude_none=True))},
        request=request,
    )
    db.commit()
    db.refresh(row)
    return _to_out(row, _tool_count(db, row.id))


@router.delete("/{server_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_server(
    server_id: int,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    row = _find(db, server_id)
    write_audit(
        db,
        admin,
        "mcp.delete",
        target_type="mcp_server",
        target_id=row.id,
        detail={"name": row.name},
        request=request,
    )
    db.delete(row)
    db.commit()


@router.get("/{server_id}/tools", response_model=list[McpToolOut])
def list_server_tools(
    server_id: int,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[McpToolOut]:
    _find(db, server_id)
    rows = db.scalars(
        select(McpTool).where(McpTool.server_id == server_id).order_by(McpTool.name.asc())
    ).all()
    return [
        McpToolOut(
            id=row.id,
            name=row.name,
            description=row.description,
            enabled=bool(row.enabled),
        )
        for row in rows
    ]


@router.post("/test", response_model=McpTestOut)
def test_unsaved_server(
    payload: McpTestRequest,
    admin: Annotated[User, Depends(require_admin)],
) -> McpTestOut:
    base_url = _validate(payload.base_url)
    api_key = payload.api_key.strip()
    timeout = float(payload.timeout_seconds)
    try:
        tools = list_tools(base_url, api_key, timeout)
        _probe_search(base_url, api_key, timeout, tools)
    except McpError as exc:
        return McpTestOut(ok=False, message=str(exc))
    return McpTestOut(
        ok=True,
        tools=[item["name"] for item in tools],
        message=f"连接成功，发现 {len(tools)} 个工具",
    )


@router.post("/{server_id}/test", response_model=McpTestOut)
def test_saved_server(
    server_id: int,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> McpTestOut:
    row = _find(db, server_id)
    api_key = decrypt_secret(row.api_key_encrypted)
    timeout = float(row.timeout_seconds)
    try:
        tools = list_tools(row.base_url, api_key, timeout)
        _probe_search(row.base_url, api_key, timeout, tools)
    except McpError as exc:
        row.last_status = "error"
        row.last_error = str(exc)
        row.last_checked_at = datetime.now(UTC)
        db.commit()
        return McpTestOut(ok=False, message=str(exc))

    row.last_status = "ok"
    row.last_error = None
    row.last_checked_at = datetime.now(UTC)
    db.commit()
    return McpTestOut(
        ok=True,
        tools=[item["name"] for item in tools],
        message=f"连接成功，发现 {len(tools)} 个工具",
    )


@router.post("/{server_id}/sync", response_model=list[McpToolOut])
def sync_tools(
    server_id: int,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[McpToolOut]:
    row = _find(db, server_id)
    try:
        tools = list_tools(
            row.base_url,
            decrypt_secret(row.api_key_encrypted),
            float(row.timeout_seconds),
        )
    except McpError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    existing = {
        item.name: item
        for item in db.scalars(
            select(McpTool).where(McpTool.server_id == row.id)
        ).all()
    }
    seen: set[str] = set()
    for tool in tools:
        name = str(tool["name"])
        seen.add(name)
        entry = existing.get(name)
        if entry is None:
            entry = McpTool(server_id=row.id, name=name)
            db.add(entry)
        entry.description = str(tool.get("description") or "")
        entry.input_schema = json.dumps(
            tool.get("input_schema") or {}, ensure_ascii=False
        )
        entry.synced_at = datetime.now(UTC)

    for name, entry in existing.items():
        if name not in seen:
            db.delete(entry)

    row.last_status = "ok"
    row.last_error = None
    row.last_checked_at = datetime.now(UTC)
    write_audit(
        db,
        admin,
        "mcp.sync",
        target_type="mcp_server",
        target_id=row.id,
        detail={"tools": sorted(seen)},
        request=request,
    )
    db.commit()

    rows = db.scalars(
        select(McpTool).where(McpTool.server_id == row.id).order_by(McpTool.name.asc())
    ).all()
    return [
        McpToolOut(
            id=item.id,
            name=item.name,
            description=item.description,
            enabled=bool(item.enabled),
        )
        for item in rows
    ]
