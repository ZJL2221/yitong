"""上线安全基线：生产密钥、密码强度、登录与注册限流。"""

import pytest
from pydantic import ValidationError

from yitong.config import DEV_JWT_SECRET, Settings, settings
from yitong.security.password import password_problem


@pytest.mark.parametrize("env", ["prod", "production", "docker"])
def test_production_rejects_default_secrets(env):
    with pytest.raises(ValidationError):
        Settings(env=env, _env_file=None)


def test_production_accepts_strong_secrets():
    configured = Settings(
        env="prod",
        jwt_secret="a" * 64,
        model_key_secret="b" * 64,
        _env_file=None,
    )

    assert configured.env == "prod"


def test_dev_allows_default_secrets():
    configured = Settings(env="dev", _env_file=None)

    assert configured.jwt_secret.get_secret_value() == DEV_JWT_SECRET


def test_cors_origins_parsed():
    configured = Settings(
        env="dev",
        cors_origins="https://a.example.com, https://b.example.com",
        _env_file=None,
    )

    assert configured.cors_origin_list == [
        "https://a.example.com",
        "https://b.example.com",
    ]


def test_password_strength():
    assert password_problem("short") == "密码至少 8 位"
    assert password_problem("password123") == "密码过于常见，请换一个"
    assert password_problem("abcdefgh") == "密码需要同时包含字母和数字"
    assert password_problem("abcdefg1") is None
    assert password_problem("abcdefg1", "abcdefg1@example.com") == "密码不能与邮箱相同"


def test_register_rejects_weak_password(auth_client):
    response = auth_client.post(
        "/auth/register",
        json={"email": "weak@example.com", "password": "password"},
    )

    assert response.status_code == 400
    assert "常见" in response.json()["detail"]


def test_change_password_rejects_weak_password(auth_client):
    auth_client.post(
        "/auth/register",
        json={"email": "weak-change@example.com", "password": "TestPass2026"},
    )
    token = auth_client.post(
        "/auth/login",
        data={"username": "weak-change@example.com", "password": "TestPass2026"},
    ).json()["access_token"]

    response = auth_client.post(
        "/auth/change-password",
        json={"current_password": "TestPass2026", "new_password": "abcdefgh"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 400
    assert "字母和数字" in response.json()["detail"]


def test_login_rate_limit(auth_client, monkeypatch):
    monkeypatch.setattr(settings, "login_max_failures", 3)
    auth_client.post(
        "/auth/register",
        json={"email": "lock@example.com", "password": "TestPass2026"},
    )

    for _ in range(3):
        response = auth_client.post(
            "/auth/login",
            data={"username": "lock@example.com", "password": "wrongpass1"},
        )
        assert response.status_code == 401

    blocked = auth_client.post(
        "/auth/login",
        data={"username": "lock@example.com", "password": "TestPass2026"},
    )
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"] == "300"

    # 换一个邮箱不受影响
    other = auth_client.post(
        "/auth/login",
        data={"username": "other@example.com", "password": "TestPass2026"},
    )
    assert other.status_code == 401


def test_login_success_clears_failures(auth_client, monkeypatch):
    monkeypatch.setattr(settings, "login_max_failures", 2)
    auth_client.post(
        "/auth/register",
        json={"email": "clear@example.com", "password": "TestPass2026"},
    )

    auth_client.post(
        "/auth/login",
        data={"username": "clear@example.com", "password": "wrongpass1"},
    )
    success = auth_client.post(
        "/auth/login",
        data={"username": "clear@example.com", "password": "TestPass2026"},
    )
    assert success.status_code == 200

    auth_client.post(
        "/auth/login",
        data={"username": "clear@example.com", "password": "wrongpass1"},
    )
    again = auth_client.post(
        "/auth/login",
        data={"username": "clear@example.com", "password": "TestPass2026"},
    )
    assert again.status_code == 200


def test_security_events_paged_and_filtered(auth_client, monkeypatch):
    """登录失败要写安全事件，管理员接口能按类型筛选并返回分页结构。"""
    monkeypatch.setattr(settings, "login_max_failures", 3)
    auth_client.post(
        "/auth/register",
        json={"email": "audit@example.com", "password": "TestPass2026"},
    )
    token = auth_client.post(
        "/auth/login",
        data={"username": "audit@example.com", "password": "TestPass2026"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    auth_client.post(
        "/auth/login",
        data={"username": "audit@example.com", "password": "wrongpass1"},
    )

    page = auth_client.get(
        "/admin/security-events?kind=login_failed", headers=headers
    ).json()

    assert page["total"] == 1
    event = page["items"][0]
    assert event["kind"] == "login_failed"
    assert event["user_email"] == "audit@example.com"
    assert event["detail"]["reason"] == "bad_password"

    # 换成不存在的类型就查不到，说明筛选条件真的生效
    empty = auth_client.get(
        "/admin/security-events?kind=mcp_error", headers=headers
    ).json()
    assert empty["total"] == 0
    assert empty["items"] == []


def test_register_rate_limit(auth_client, monkeypatch):
    monkeypatch.setattr(settings, "register_max_per_hour", 2)
    auth_client.post(
        "/auth/register",
        json={"email": "first@example.com", "password": "TestPass2026"},
    )

    invalid_invite = auth_client.post(
        "/auth/register",
        json={
            "email": "second@example.com",
            "password": "TestPass2026",
            "invite_code": "NOT-A-REAL-CODE",
        },
    )
    assert invalid_invite.status_code == 400

    blocked = auth_client.post(
        "/auth/register",
        json={
            "email": "third@example.com",
            "password": "TestPass2026",
            "invite_code": "NOT-A-REAL-CODE",
        },
    )
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"] == "3600"
