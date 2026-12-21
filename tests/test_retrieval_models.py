"""检索模型预设接口测试：添加、探测、Key 掩码、占用保护。"""

import yitong.api.retrieval_models as api_module


def _create(client, **overrides):
    payload = {
        "kind": "embedding",
        "name": "test-embed",
        "provider": "ollama",
        "base_url": "http://127.0.0.1:11434",
    }
    payload.update(overrides)
    return client.post("/admin/retrieval-models", json=payload)


def test_create_embedding_leaves_dimension_blank(client_with_admin, monkeypatch):
    """留空就是不声明维度，探测只用于验证连通性，不写进配置。"""
    client, db, user = client_with_admin
    monkeypatch.setattr(api_module, "probe_dimension", lambda config: 1024)

    response = _create(client)

    assert response.status_code == 200
    data = response.json()
    assert data["dim"] is None
    assert data["has_key"] is False
    assert client.get("/admin/retrieval-models?kind=embedding").json()[0]["name"] == "test-embed"


def test_create_embedding_keeps_explicit_dimension(client_with_admin, monkeypatch):
    client, db, user = client_with_admin
    monkeypatch.setattr(api_module, "probe_dimension", lambda config: 768)

    response = _create(client, dim=768)

    assert response.status_code == 200
    assert response.json()["dim"] == 768


def test_api_key_is_not_returned(client_with_admin, monkeypatch):
    client, db, user = client_with_admin
    monkeypatch.setattr(api_module, "probe_dimension", lambda config: 1024)

    response = _create(client, api_key="sk-super-secret")

    assert response.status_code == 200
    assert response.json()["has_key"] is True
    assert "sk-super-secret" not in response.text


def test_create_rerank(client_with_admin, monkeypatch):
    client, db, user = client_with_admin
    monkeypatch.setattr(
        api_module, "rerank_scores", lambda query, documents, config: [(0, 0.9)]
    )

    response = _create(
        client,
        kind="rerank",
        name="bge-reranker",
        provider="openai",
        base_url="http://127.0.0.1:8080",
        api_key="sk-key",
    )

    assert response.status_code == 200
    assert response.json()["dim"] is None


def test_test_connection_returns_dimension(client_with_admin, monkeypatch):
    client, db, user = client_with_admin
    monkeypatch.setattr(api_module, "probe_dimension", lambda config: 768)

    response = client.post(
        "/admin/retrieval-models/test",
        json={
            "kind": "embedding",
            "name": "cloud-embed",
            "provider": "openai",
            "base_url": "https://api.example.com/v1",
            "api_key": "sk-key",
        },
    )

    assert response.status_code == 200
    assert response.json()["dim"] == 768


def test_delete_in_use_model_is_rejected(client_with_admin, monkeypatch):
    client, db, user = client_with_admin
    monkeypatch.setattr(api_module, "probe_dimension", lambda config: 1024)
    created = _create(client).json()

    selected = client.put(
        "/admin/rag-settings", json={"embedding_model_id": created["id"]}
    )
    assert selected.status_code == 200

    response = client.delete(f"/admin/retrieval-models/{created['id']}")

    assert response.status_code == 400
    assert "正在使用" in response.json()["detail"]


def test_update_model_reprobes_dimension(client_with_admin, monkeypatch):
    client, db, user = client_with_admin
    monkeypatch.setattr(api_module, "probe_dimension", lambda config: 1024)
    created = _create(client).json()

    monkeypatch.setattr(api_module, "probe_dimension", lambda config: 1536)
    response = client.put(
        f"/admin/retrieval-models/{created['id']}",
        json={
            "kind": "embedding",
            "name": "test-embed-v2",
            "provider": "openai",
            "base_url": "https://api.example.com/v1",
            "dim": 1536,
        },
    )

    assert response.status_code == 200
    assert response.json()["name"] == "test-embed-v2"
    assert response.json()["dim"] == 1536


def test_rag_switch_persists(client_with_admin):
    client, db, user = client_with_admin

    assert client.put("/admin/rag-settings", json={"enabled": False}).json()["enabled"] is False
    assert client.get("/admin/rag-settings").json()["enabled"] is False

    assert client.put("/admin/rag-settings", json={"enabled": True}).json()["enabled"] is True


def test_normal_user_forbidden(client_with_user):
    client, db, user = client_with_user

    assert client.get("/admin/retrieval-models?kind=embedding").status_code == 403
