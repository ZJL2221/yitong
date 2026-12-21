"""Tavily MCP 搜索：优先使用，失败由调用方降级到 360。"""

import logging

from sqlalchemy import select

from yitong.db.models import McpServer, McpTool
from yitong.db.session import SessionLocal
from yitong.mcp_client import McpError, call_tool_json, list_tools
from yitong.security.crypto import decrypt_secret
from yitong.security.events import record_event

logger = logging.getLogger(__name__)


def _pick_search_tool(names: list[str]) -> str | None:
    """优先找名字里带 search 的工具；Tavily 是 tavily_search。"""
    for name in names:
        if "search" in name.lower():
            return name
    return None


def _parse_results(payload: dict | list, max_results: int) -> list[dict]:
    if isinstance(payload, dict):
        items = payload.get("results")
    else:
        items = payload
    if not isinstance(items, list):
        return []

    hits: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        title = str(item.get("title") or "").strip()
        snippet = str(
            item.get("content") or item.get("snippet") or item.get("description") or ""
        ).strip()
        if not url or not title:
            continue
        hits.append(
            {
                "title": title,
                "url": url,
                "snippet": snippet,
                "source": "Tavily",
            }
        )
        if len(hits) >= max_results:
            break
    return hits


def search_tavily(query: str, max_results: int = 5) -> list[dict]:
    """通过已启用的 MCP 服务搜索；没有配置或失败时返回空列表。"""
    with SessionLocal() as db:
        server = db.scalar(
            select(McpServer)
            .where(McpServer.enabled.is_(True))
            .order_by(McpServer.id.asc())
        )
        if server is None or not server.api_key_encrypted:
            return []

        tool_name = db.scalar(
            select(McpTool.name).where(
                McpTool.server_id == server.id,
                McpTool.enabled.is_(True),
                McpTool.name.ilike("%search%"),
            )
        )
        api_key = decrypt_secret(server.api_key_encrypted)
        timeout = float(server.timeout_seconds)

        try:
            if not tool_name:
                tools = list_tools(server.base_url, api_key, timeout)
                tool_name = _pick_search_tool([item["name"] for item in tools])
                if not tool_name:
                    logger.warning("MCP 服务没有搜索工具")
                    return []

            payload = call_tool_json(
                server.base_url,
                api_key,
                tool_name,
                {"query": query, "max_results": max_results},
                timeout,
            )
        except McpError as exc:
            # 调用方会降级到 360，但服务端波动要留痕，管理员才看得到
            record_event(
                db,
                None,
                "mcp_error",
                {
                    "server": server.name,
                    "tool": tool_name or "",
                    "error": str(exc)[:300],
                },
            )
            db.commit()
            raise

    return _parse_results(payload, max_results)


__all__ = ["McpError", "search_tavily"]
