"""远程 MCP 客户端：Streamable HTTP，目前用于 Tavily 搜索。"""

import asyncio
import ipaddress
import json
import logging
from urllib.parse import urlparse

import httpx2
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client

logger = logging.getLogger(__name__)

BLOCKED_HOSTS = {
    "localhost",
    "metadata.google.internal",
    "169.254.169.254",
}


class McpError(RuntimeError):
    """MCP 连接或工具调用失败。"""


def validate_mcp_url(raw: str) -> str:
    """只允许 http/https，挡掉本机、内网和云元数据地址。"""
    url = (raw or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("MCP 地址必须是 http/https 地址")

    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("MCP 地址缺少主机名")
    if host in BLOCKED_HOSTS or host.endswith(".localhost") or host.endswith(".local"):
        raise ValueError("不允许访问本机或内网地址")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
    ):
        raise ValueError("不允许访问本机或内网地址")

    return url


def build_mcp_url(base_url: str, api_key: str) -> str:
    """统一用 Authorization 头鉴权，避免把密钥拼进 URL 和日志。"""
    return base_url


async def _open_session(url: str, api_key: str, timeout: float, action):
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    client = httpx2.AsyncClient(headers=headers, timeout=timeout)
    try:
        async with streamable_http_client(url, http_client=client) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=timeout) as session:
                await session.initialize()
                return await action(session)
    finally:
        await client.aclose()


def _run(url: str, api_key: str, timeout: float, action):
    try:
        return asyncio.run(
            asyncio.wait_for(_open_session(url, api_key, timeout, action), timeout)
        )
    except McpError:
        raise
    except Exception as exc:
        raise McpError(f"MCP 调用失败：{exc}") from exc


def list_tools(base_url: str, api_key: str, timeout: float = 20.0) -> list[dict]:
    """初始化连接并拉取工具列表。"""
    url = build_mcp_url(validate_mcp_url(base_url), api_key)

    async def action(session: ClientSession):
        result = await session.list_tools()
        return [
            {
                "name": tool.name,
                "description": tool.description or "",
                "input_schema": tool.input_schema or {},
            }
            for tool in result.tools
        ]

    return _run(url, api_key, timeout, action)


def call_tool_json(
    base_url: str,
    api_key: str,
    tool_name: str,
    arguments: dict,
    timeout: float = 20.0,
) -> dict | list:
    """调用 MCP 工具，把返回内容转成 JSON；Tavily 搜索返回 results 数组。"""
    url = build_mcp_url(validate_mcp_url(base_url), api_key)

    async def action(session: ClientSession):
        return await session.call_tool(
            tool_name,
            arguments=arguments,
            read_timeout_seconds=timeout,
        )

    result = _run(url, api_key, timeout, action)
    if getattr(result, "is_error", False):
        text = "\n".join(
            block.text
            for block in result.content
            if isinstance(block, types.TextContent) and block.text
        )
        raise McpError(text or "MCP 工具返回错误")

    structured = getattr(result, "structured_content", None)
    if isinstance(structured, (dict, list)):
        if isinstance(structured, dict) and structured.get("error") and not structured.get("results"):
            raise McpError(_error_text(structured))
        return structured

    text = "\n".join(
        block.text
        for block in result.content
        if isinstance(block, types.TextContent) and block.text
    )
    if not text:
        return {}
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise McpError("MCP 工具返回的不是 JSON") from exc
    if isinstance(payload, dict) and payload.get("error") and not payload.get("results"):
        raise McpError(_error_text(payload))
    return payload


def _error_text(payload: dict) -> str:
    detail = payload.get("detail")
    if isinstance(detail, dict):
        detail = detail.get("error")
    return f"MCP 工具返回错误：{payload.get('error')} {detail or ''}".strip()
