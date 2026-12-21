"""个性化设置接口测试。"""


def test_default_prompt(client_with_admin):
    client, db, user = client_with_admin

    data = client.get("/admin/agent-settings").json()

    assert "易通" in data["system_prompt"]
    assert data["long_term_memory"] == ""


def test_update_persists(client_with_admin):
    client, db, user = client_with_admin

    updated = client.put(
        "/admin/agent-settings",
        json={"system_prompt": "你是测试助手。", "long_term_memory": "- 用户叫小明"},
    )
    again = client.get("/admin/agent-settings").json()

    assert updated.status_code == 200
    assert again["system_prompt"] == "你是测试助手。"
    assert again["long_term_memory"] == "- 用户叫小明"


def test_normal_user_forbidden(client_with_user):
    client, db, user = client_with_user

    assert client.get("/admin/agent-settings").status_code == 403
    assert (
        client.put(
            "/admin/agent-settings", json={"long_term_memory": "被污染的长期记忆"}
        ).status_code
        == 403
    )
