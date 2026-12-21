"""管理员模型目录测试：权限、掩码、唯一默认、同步。"""

import yitong.api.admin_models as admin_module


class FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {"models": [{"name": "llama3:8b"}, {"name": "test-model"}]}


def test_normal_user_forbidden(client_with_user):
    client, db, user = client_with_user

    assert client.get("/admin/models").status_code == 403
    assert client.post("/admin/models", json={"provider": "ollama", "model_name": "x"}).status_code == 403


def test_admin_list(client_with_admin):
    client, db, user = client_with_admin

    response = client.get("/admin/models")

    assert response.status_code == 200
    assert response.json()[0]["model_name"] == "test-model"


def test_admin_create_masks_api_key(client_with_admin):
    client, db, user = client_with_admin

    response = client.post(
        "/admin/models",
        json={
            "provider": "openai",
            "model_name": "gpt-4o-mini",
            "base_url": "https://api.openai.com/v1",
            "api_key": "sk-abcdefghijklmnop",
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["api_key_masked"] == "sk-...mnop"
    assert "api_key" not in data


def test_only_one_default(client_with_admin):
    client, db, user = client_with_admin

    created = client.post(
        "/admin/models",
        json={"provider": "openai", "model_name": "gpt-4o-mini", "api_key": "sk-test1234567890", "is_default": True},
    ).json()

    listed = client.get("/admin/models").json()
    defaults = [m for m in listed if m["is_default"]]

    assert len(defaults) == 1
    assert defaults[0]["id"] == created["id"]


def test_model_thinking_settings(client_with_admin):
    client, db, user = client_with_admin
    created = client.post(
        "/admin/models",
        json={
            "provider": "ollama",
            "model_name": "think-model",
            "thinking_enabled": True,
            "thinking_effort": "max",
        },
    ).json()

    assert created["thinking_enabled"] is True
    assert created["thinking_effort"] == "max"

    updated = client.patch(
        f"/admin/models/{created['id']}",
        json={"thinking_enabled": False, "thinking_effort": "high"},
    ).json()
    assert updated["thinking_enabled"] is False
    assert updated["thinking_effort"] == "high"


def test_delete_model(client_with_admin):
    client, db, user = client_with_admin

    created = client.post(
        "/admin/models", json={"provider": "ollama", "model_name": "temp-model"}
    ).json()

    assert client.delete(f"/admin/models/{created['id']}").status_code == 204
    assert all(m["id"] != created["id"] for m in client.get("/admin/models").json())


def test_sync_ollama_adds_missing(client_with_admin, monkeypatch):
    client, db, user = client_with_admin
    monkeypatch.setattr(admin_module.httpx, "get", lambda url, timeout: FakeResponse())

    response = client.post("/admin/models/sync-ollama")

    assert response.status_code == 200
    names = [m["model_name"] for m in response.json()]
    assert "llama3:8b" in names
    assert names.count("test-model") == 1


def test_delete_provider_removes_its_models(client_with_admin):
    """删除供应商时，其下模型一并删除。"""
    client, db, user = client_with_admin

    created = client.post(
        "/admin/models",
        json={
            "provider": "openai",
            "model_name": "gpt-4o-mini",
            "base_url": "https://api.example.com/v1",
            "api_key": "sk-test1234567890",
        },
    ).json()
    provider_id = created["provider_id"]

    assert client.delete(f"/admin/models/providers/{provider_id}").status_code == 204

    remaining = client.get("/admin/models").json()
    assert all(m["provider_id"] != provider_id for m in remaining)


def test_delete_missing_provider_returns_404(client_with_admin):
    client, db, user = client_with_admin
    assert client.delete("/admin/models/providers/9999").status_code == 404


def test_chat_without_default_model_returns_409(client_with_user):
    client, db, user = client_with_user

    from yitong.db.models import ModelCatalog

    for entry in db.query(ModelCatalog).all():
        db.delete(entry)
    db.commit()

    response = client.post("/chat", json={"message": "你好"})

    assert response.status_code == 409


def test_second_model_reuses_provider_key(client_with_admin):
    """同一供应商加第二个模型时，密钥留空应沿用已存密钥。"""
    client, db, user = client_with_admin

    first = client.post(
        "/admin/models",
        json={
            "provider": "deepseek",
            "model_name": "deepseek-chat",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "sk-first-key-123456",
        },
    )
    assert first.status_code == 201

    second = client.post(
        "/admin/models",
        json={
            "provider": "deepseek",
            "model_name": "deepseek-reasoner",
            "base_url": "https://api.deepseek.com/v1",
        },
    )

    assert second.status_code == 201
    assert second.json()["provider_id"] == first.json()["provider_id"]
    assert second.json()["api_key_masked"] == "sk-...3456"


def test_duplicate_model_rejected(client_with_admin):
    client, db, user = client_with_admin

    payload = {"provider": "ollama", "model_name": "dup-model"}
    assert client.post("/admin/models", json=payload).status_code == 201
    assert client.post("/admin/models", json=payload).status_code == 409


class FakeModelsResponse:
    status_code = 200

    def json(self):
        return {"data": [{"id": "gpt-4o-mini"}, {"id": "gpt-4o"}]}


def test_discover_models_uses_saved_key(client_with_admin, monkeypatch):
    client, db, user = client_with_admin

    created = client.post(
        "/admin/models",
        json={
            "provider": "openai",
            "model_name": "gpt-4o-mini",
            "base_url": "https://api.openai.com/v1",
            "api_key": "sk-test1234567890",
        },
    ).json()

    seen = {}

    def fake_get(url, headers, timeout, follow_redirects):
        seen["url"] = url
        seen["auth"] = headers.get("Authorization")
        return FakeModelsResponse()

    monkeypatch.setattr(admin_module.httpx, "get", fake_get)

    response = client.post(
        "/admin/models/discover", json={"provider_id": created["provider_id"]}
    )

    assert response.status_code == 200
    assert response.json()["count"] == 2
    assert "gpt-4o" in response.json()["models"]
    assert seen["url"] == "https://api.openai.com/v1/models"
    assert seen["auth"] == "Bearer sk-test1234567890"


def test_discover_requires_key_for_new_openai_provider(client_with_admin):
    client, db, user = client_with_admin

    response = client.post(
        "/admin/models/discover",
        json={"provider": "openai", "base_url": "https://api.example.com/v1"},
    )

    assert response.status_code == 400
    assert "密钥" in response.json()["detail"]
