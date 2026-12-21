"""MCP 管理与联网搜索降级测试。"""

import pytest

import yitong.api.admin_mcp as admin_mcp
from yitong.mcp_client import validate_mcp_url


def test_validate_mcp_url_blocks_internal():
    for url in (
        "http://127.0.0.1:8000/mcp",
        "http://localhost/mcp",
        "http://192.168.1.2/mcp",
    ):
        with pytest.raises(ValueError):
            validate_mcp_url(url)

    assert validate_mcp_url("https://mcp.tavily.com/mcp/").startswith("https://")


def test_mcp_crud_and_sync(client_with_admin, monkeypatch):
    client, db, user = client_with_admin
    tools = [
        {"name": "tavily_search", "description": "搜索", "input_schema": {}}
    ]
    monkeypatch.setattr(admin_mcp, "list_tools", lambda *args, **kwargs: tools)
    monkeypatch.setattr(
        admin_mcp,
        "call_tool_json",
        lambda *args, **kwargs: {"results": [{"title": "t", "url": "https://a"}]},
    )

    created = client.post(
        "/admin/mcp-servers",
        json={
            "name": "Tavily",
            "base_url": "https://mcp.tavily.com/mcp/",
            "api_key": "tvly-test-key",
            "enabled": True,
            "timeout_seconds": 20,
        },
    )
    assert created.status_code == 200
    data = created.json()
    assert data["api_key_masked"] != "tvly-test-key"
    server_id = data["id"]

    assert client.get("/admin/mcp-servers").json()[0]["tool_count"] == 0

    tested = client.post(f"/admin/mcp-servers/{server_id}/test")
    assert tested.json()["ok"] is True
    assert tested.json()["tools"] == ["tavily_search"]

    synced = client.post(f"/admin/mcp-servers/{server_id}/sync")
    assert synced.status_code == 200
    assert synced.json()[0]["name"] == "tavily_search"

    tools_list = client.get(f"/admin/mcp-servers/{server_id}/tools")
    assert tools_list.json()[0]["name"] == "tavily_search"

    updated = client.put(f"/admin/mcp-servers/{server_id}", json={"api_key": ""})
    assert updated.status_code == 200

    assert client.delete(f"/admin/mcp-servers/{server_id}").status_code == 204


def test_mcp_requires_admin(client_with_user):
    client, db, user = client_with_user

    assert client.get("/admin/mcp-servers").status_code == 403
