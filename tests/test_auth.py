"""注册接口测试：用临时 SQLite，不碰真实数据库。"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from yitong.db.base import Base
from yitong.db.session import get_db
from yitong.main import app


@pytest.fixture
def client(tmp_path):
    db_path = tmp_path / "test.db"
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    test_client = TestClient(app)
    yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_register_first_user_is_admin(client):
    response = client.post(
        "/auth/register",
        json={"email": "first@example.com", "password": "TestPass2026"},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "first@example.com"
    assert data["role"] == "admin"
    assert "password" not in data
    assert "password_hash" not in data


def _admin_token(client) -> str:
    """建好初始化管理员并登录，返回 token。"""
    client.post(
        "/auth/register",
        json={"email": "first@example.com", "password": "TestPass2026"},
    )
    login = client.post(
        "/auth/login",
        data={"username": "first@example.com", "password": "TestPass2026"},
    )
    return login.json()["access_token"]


def _create_invite(client, token: str, **payload) -> dict:
    response = client.post(
        "/admin/invites",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    return response.json()


def test_register_second_user_requires_invite(client):
    _admin_token(client)

    response = client.post(
        "/auth/register",
        json={"email": "second@example.com", "password": "TestPass2026"},
    )

    assert response.status_code == 400
    assert "邀请码" in response.json()["detail"]


def test_register_second_user_is_user(client):
    token = _admin_token(client)
    invite = _create_invite(client, token)

    response = client.post(
        "/auth/register",
        json={
            "email": "second@example.com",
            "password": "TestPass2026",
            "invite_code": invite["code"],
        },
    )

    assert response.status_code == 201
    assert response.json()["role"] == "user"


def test_invite_can_bind_email(client):
    token = _admin_token(client)
    invite = _create_invite(client, token, email="bound@example.com")

    wrong = client.post(
        "/auth/register",
        json={
            "email": "other@example.com",
            "password": "TestPass2026",
            "invite_code": invite["code"],
        },
    )
    assert wrong.status_code == 400

    right = client.post(
        "/auth/register",
        json={
            "email": "bound@example.com",
            "password": "TestPass2026",
            "invite_code": invite["code"],
        },
    )
    assert right.status_code == 201


def test_invite_single_use(client):
    token = _admin_token(client)
    invite = _create_invite(client, token)

    first = client.post(
        "/auth/register",
        json={
            "email": "a@example.com",
            "password": "TestPass2026",
            "invite_code": invite["code"],
        },
    )
    second = client.post(
        "/auth/register",
        json={
            "email": "b@example.com",
            "password": "TestPass2026",
            "invite_code": invite["code"],
        },
    )

    assert first.status_code == 201
    assert second.status_code == 400


def test_unknown_invite_rejected(client):
    _admin_token(client)

    response = client.post(
        "/auth/register",
        json={
            "email": "nobody@example.com",
            "password": "TestPass2026",
            "invite_code": "NOT-A-REAL-CODE",
        },
    )

    assert response.status_code == 400


def test_register_duplicate_email(client):
    payload = {"email": "dup@example.com", "password": "TestPass2026"}
    client.post("/auth/register", json=payload)

    response = client.post("/auth/register", json=payload)

    assert response.status_code == 409


def test_register_invalid_email(client):
    response = client.post(
        "/auth/register",
        json={"email": "not-an-email", "password": "TestPass2026"},
    )

    assert response.status_code == 422


def test_register_short_password(client):
    response = client.post(
        "/auth/register",
        json={"email": "short@example.com", "password": "123"},
    )

    assert response.status_code == 400
    assert "至少 8 位" in response.json()["detail"]


def test_login_success(client):
    client.post(
        "/auth/register",
        json={"email": "login@example.com", "password": "TestPass2026"},
    )

    response = client.post(
        "/auth/login",
        data={"username": "login@example.com", "password": "TestPass2026"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["access_token"]


def test_login_wrong_password(client):
    client.post(
        "/auth/register",
        json={"email": "wrong@example.com", "password": "TestPass2026"},
    )

    response = client.post(
        "/auth/login",
        data={"username": "wrong@example.com", "password": "wrongpass"},
    )

    assert response.status_code == 401


def test_change_password(client):
    client.post(
        "/auth/register",
        json={"email": "change@example.com", "password": "TestPass2026"},
    )
    token = client.post(
        "/auth/login",
        data={"username": "change@example.com", "password": "TestPass2026"},
    ).json()["access_token"]

    wrong = client.post(
        "/auth/change-password",
        json={"current_password": "wrongpass", "new_password": "newTestPass2026"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert wrong.status_code == 400

    same = client.post(
        "/auth/change-password",
        json={"current_password": "TestPass2026", "new_password": "TestPass2026"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert same.status_code == 400

    changed = client.post(
        "/auth/change-password",
        json={"current_password": "TestPass2026", "new_password": "newTestPass2026"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert changed.status_code == 200
    new_token = changed.json()["access_token"]

    # 旧 token 立即失效，新 token 可用
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {new_token}"}).status_code
        == 200
    )

    # 旧密码登录失败，新密码可以登录
    old_login = client.post(
        "/auth/login",
        data={"username": "change@example.com", "password": "TestPass2026"},
    )
    assert old_login.status_code == 401
    new_login = client.post(
        "/auth/login",
        data={"username": "change@example.com", "password": "newTestPass2026"},
    )
    assert new_login.status_code == 200


def test_me_requires_token(client):
    response = client.get("/auth/me")

    assert response.status_code == 401


def test_me_with_token(client):
    client.post(
        "/auth/register",
        json={"email": "me@example.com", "password": "TestPass2026"},
    )
    login = client.post(
        "/auth/login",
        data={"username": "me@example.com", "password": "TestPass2026"},
    )
    token = login.json()["access_token"]

    response = client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == "me@example.com"
