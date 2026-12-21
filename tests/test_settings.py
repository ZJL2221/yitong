"""用户设置测试：默认值、更新、校验、互不影响。"""

from yitong.db.models import ModelCatalog


def test_default_settings(client_with_user):
    client, db, user = client_with_user

    response = client.get("/me/settings")

    assert response.status_code == 200
    assert response.json() == {
        "language": "zh",
        "theme": "light",
        "font_size": 18,
        "web_search": False,
        "model_id": None,
    }


def test_select_model_preference(client_with_admin):
    """聊天框切换模型：写进个人设置，并在可用列表里标记为当前模型。"""
    client, db, user = client_with_admin

    created = client.post(
        "/admin/models", json={"provider": "ollama", "model_name": "second-model"}
    ).json()

    response = client.put("/me/settings", json={"model_id": created["id"]})

    assert response.status_code == 200
    assert response.json()["model_id"] == created["id"]

    available = client.get("/models/available").json()
    assert available["current_id"] == created["id"]
    assert any(item["model_name"] == "second-model" for item in available["models"])


def test_normal_user_cannot_switch_model(client_with_user):
    """普通用户没有切换模型的权限，直接调接口也拒绝。"""
    client, db, user = client_with_user

    response = client.put("/me/settings", json={"model_id": 1})

    assert response.status_code == 403
    assert "管理员" in response.json()["detail"]

    default_id = db.query(ModelCatalog).filter(ModelCatalog.is_default.is_(True)).one().id
    available = client.get("/models/available").json()
    assert available["current_id"] == default_id


def test_update_web_search_persists(client_with_user):
    client, db, user = client_with_user

    client.put("/me/settings", json={"web_search": True})

    assert client.get("/me/settings").json()["web_search"] is True


def test_update_language(client_with_user):
    client, db, user = client_with_user

    response = client.put("/me/settings", json={"language": "en"})

    assert response.status_code == 200
    assert response.json()["language"] == "en"
    assert response.json()["theme"] == "light"


def test_update_theme_persists(client_with_user):
    client, db, user = client_with_user

    client.put("/me/settings", json={"theme": "dark"})
    again = client.get("/me/settings")

    assert again.json()["theme"] == "dark"


def test_update_font_size_persists(client_with_user):
    client, db, user = client_with_user

    response = client.put("/me/settings", json={"font_size": 18})

    assert response.status_code == 200
    assert response.json()["font_size"] == 18
    assert client.get("/me/settings").json()["font_size"] == 18
    assert client.put("/me/settings", json={"font_size": 30}).status_code == 422


def test_invalid_theme_rejected(client_with_user):
    client, db, user = client_with_user

    response = client.put("/me/settings", json={"theme": "neon"})

    assert response.status_code == 422


def test_settings_require_login():
    from fastapi.testclient import TestClient

    from yitong.main import app

    assert TestClient(app).get("/me/settings").status_code == 401
