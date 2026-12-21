"""上下文管理接口测试。"""


def test_default_context_settings(client_with_admin):
    client, db, user = client_with_admin

    response = client.get("/admin/context-settings")

    assert response.status_code == 200
    data = response.json()
    assert data["max_input_tokens"] == 8000
    assert data["max_context_tokens"] == 32000
    assert data["max_history_tokens"] == 6000
    assert data["max_output_tokens"] == 4096
    assert data["attachment_tokens"] == 8000
    assert data["retrieval_tokens"] == 5000
    assert data["long_term_memory_tokens"] == 2000
    assert data["tool_max_rounds"] == 3


def test_update_context_settings_persists(client_with_admin):
    client, db, user = client_with_admin

    updated = client.put(
        "/admin/context-settings",
        json={
            "max_input_tokens": 1500,
            "max_context_tokens": 12000,
            "max_history_tokens": 1000,
            "max_output_tokens": 512,
            "attachment_tokens": 6000,
            "retrieval_tokens": 3000,
            "long_term_memory_tokens": 800,
            "tool_max_rounds": 8,
        },
    )
    again = client.get("/admin/context-settings")

    assert updated.status_code == 200
    assert again.json()["max_input_tokens"] == 1500
    assert again.json()["max_context_tokens"] == 12000
    assert again.json()["max_history_tokens"] == 1000
    assert again.json()["max_output_tokens"] == 512
    assert again.json()["attachment_tokens"] == 6000
    assert again.json()["retrieval_tokens"] == 3000
    assert again.json()["long_term_memory_tokens"] == 800
    assert again.json()["tool_max_rounds"] == 8


def test_context_settings_validation(client_with_admin):
    client, db, user = client_with_admin

    assert client.put("/admin/context-settings", json={"max_input_tokens": 0}).status_code == 422
    assert (
        client.put("/admin/context-settings", json={"max_context_tokens": 100}).status_code == 422
    )


def test_normal_user_forbidden(client_with_user):
    client, db, user = client_with_user

    assert client.get("/admin/context-settings").status_code == 403
    assert client.put("/admin/context-settings", json={"max_input_tokens": 1000}).status_code == 403


def test_user_can_read_input_limit(client_with_user):
    client, db, user = client_with_user

    response = client.get("/me/limits")

    assert response.status_code == 200
    assert response.json()["max_input_tokens"] == 8000
    assert response.json()["attachment_token_budget"] == 8000


def test_input_limit_reflects_admin_setting(client_with_admin):
    client, db, user = client_with_admin
    client.put("/admin/context-settings", json={"max_input_tokens": 1234})

    response = client.get("/me/limits")

    assert response.status_code == 200
    assert response.json()["max_input_tokens"] == 1234
