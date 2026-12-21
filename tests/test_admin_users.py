"""用户管理接口测试：邀请码、禁用、重置密码、删除与审计。"""


def _admin_token(client) -> str:
    client.post(
        "/auth/register",
        json={"email": "admin@example.com", "password": "TestPass2026"},
    )
    login = client.post(
        "/auth/login",
        data={"username": "admin@example.com", "password": "TestPass2026"},
    )
    return login.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_user(client, admin_token: str, email: str = "user@example.com") -> str:
    """建邀请码 → 注册 → 登录，返回普通用户 token。"""
    invite = client.post(
        "/admin/invites", json={}, headers=_headers(admin_token)
    ).json()
    client.post(
        "/auth/register",
        json={
            "email": email,
            "password": "TestPass2026",
            "invite_code": invite["code"],
        },
    )
    login = client.post(
        "/auth/login",
        data={"username": email, "password": "TestPass2026"},
    )
    return login.json()["access_token"]


def _list_users(client, admin_token: str, query: str = "") -> dict:
    response = client.get(
        f"/admin/users?page_size=100{query}", headers=_headers(admin_token)
    )
    assert response.status_code == 200
    return response.json()


def _user_id(client, admin_token: str, email: str) -> int:
    users = _list_users(client, admin_token)["items"]
    return next(item["id"] for item in users if item["email"] == email)


def test_admin_users_requires_admin(auth_client):
    admin_token = _admin_token(auth_client)
    user_token = _create_user(auth_client, admin_token)

    response = auth_client.get("/admin/users", headers=_headers(user_token))

    assert response.status_code == 403


def test_list_users_shows_last_login(auth_client):
    admin_token = _admin_token(auth_client)
    _create_user(auth_client, admin_token)

    response = auth_client.get("/admin/users", headers=_headers(admin_token))

    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2
    users = data["items"]
    assert [u["email"] for u in users] == ["admin@example.com", "user@example.com"]
    assert users[0]["role"] == "admin"
    assert users[0]["last_login_at"] is not None
    assert users[1]["role"] == "user"
    assert users[1]["today_tokens"] == 0
    assert users[1]["session_count"] == 0


def test_cannot_disable_self(auth_client):
    admin_token = _admin_token(auth_client)
    admin_id = _user_id(auth_client, admin_token, "admin@example.com")

    response = auth_client.patch(
        f"/admin/users/{admin_id}",
        json={"is_active": False},
        headers=_headers(admin_token),
    )

    assert response.status_code == 400


def test_disable_blocks_login_and_old_token(auth_client):
    admin_token = _admin_token(auth_client)
    user_token = _create_user(auth_client, admin_token)
    user_id = _user_id(auth_client, admin_token, "user@example.com")

    assert auth_client.get("/auth/me", headers=_headers(user_token)).status_code == 200

    disabled = auth_client.patch(
        f"/admin/users/{user_id}",
        json={"is_active": False},
        headers=_headers(admin_token),
    )
    assert disabled.status_code == 200
    assert disabled.json()["is_active"] is False

    # 旧 token 立即失效，密码登录也被拒绝
    assert auth_client.get("/auth/me", headers=_headers(user_token)).status_code == 401
    login = auth_client.post(
        "/auth/login",
        data={"username": "user@example.com", "password": "TestPass2026"},
    )
    assert login.status_code == 403

    enabled = auth_client.patch(
        f"/admin/users/{user_id}",
        json={"is_active": True},
        headers=_headers(admin_token),
    )
    assert enabled.status_code == 200
    login_again = auth_client.post(
        "/auth/login",
        data={"username": "user@example.com", "password": "TestPass2026"},
    )
    assert login_again.status_code == 200


def test_reset_password_invalidates_old_login(auth_client):
    admin_token = _admin_token(auth_client)
    user_token = _create_user(auth_client, admin_token)
    user_id = _user_id(auth_client, admin_token, "user@example.com")

    response = auth_client.post(
        f"/admin/users/{user_id}/reset-password",
        headers=_headers(admin_token),
    )

    assert response.status_code == 200
    temporary = response.json()["temporary_password"]
    assert len(temporary) == 12

    # 旧密码、旧 token 都不再可用，临时密码可以登录
    old_login = auth_client.post(
        "/auth/login",
        data={"username": "user@example.com", "password": "TestPass2026"},
    )
    assert old_login.status_code == 401
    assert auth_client.get("/auth/me", headers=_headers(user_token)).status_code == 401

    new_login = auth_client.post(
        "/auth/login",
        data={"username": "user@example.com", "password": temporary},
    )
    assert new_login.status_code == 200


def test_user_can_replace_temporary_password(auth_client):
    """管理员重置发的临时密码，用户可以自己改成正式密码。"""
    admin_token = _admin_token(auth_client)
    _create_user(auth_client, admin_token)
    user_id = _user_id(auth_client, admin_token, "user@example.com")

    temporary = auth_client.post(
        f"/admin/users/{user_id}/reset-password",
        headers=_headers(admin_token),
    ).json()["temporary_password"]
    temp_token = auth_client.post(
        "/auth/login",
        data={"username": "user@example.com", "password": temporary},
    ).json()["access_token"]

    changed = auth_client.post(
        "/auth/change-password",
        json={"current_password": temporary, "new_password": "mychoice12345"},
        headers=_headers(temp_token),
    )
    assert changed.status_code == 200

    login = auth_client.post(
        "/auth/login",
        data={"username": "user@example.com", "password": "mychoice12345"},
    )
    assert login.status_code == 200


def test_delete_user(auth_client):
    admin_token = _admin_token(auth_client)
    _create_user(auth_client, admin_token)
    user_id = _user_id(auth_client, admin_token, "user@example.com")

    response = auth_client.delete(
        f"/admin/users/{user_id}", headers=_headers(admin_token)
    )

    assert response.status_code == 204
    users = _list_users(auth_client, admin_token)["items"]
    assert [u["email"] for u in users] == ["admin@example.com"]

    login = auth_client.post(
        "/auth/login",
        data={"username": "user@example.com", "password": "TestPass2026"},
    )
    assert login.status_code == 401


def test_cannot_delete_last_admin(auth_client):
    admin_token = _admin_token(auth_client)
    admin_id = _user_id(auth_client, admin_token, "admin@example.com")

    response = auth_client.delete(
        f"/admin/users/{admin_id}", headers=_headers(admin_token)
    )

    assert response.status_code == 400


def test_revoked_invite_cannot_register(auth_client):
    admin_token = _admin_token(auth_client)
    invite = auth_client.post(
        "/admin/invites",
        json={"max_uses": 3},
        headers=_headers(admin_token),
    ).json()

    revoked = auth_client.delete(
        f"/admin/invites/{invite['id']}", headers=_headers(admin_token)
    )
    assert revoked.status_code == 204

    response = auth_client.post(
        "/auth/register",
        json={
            "email": "late@example.com",
            "password": "TestPass2026",
            "invite_code": invite["code"],
        },
    )
    assert response.status_code == 400

    invites = auth_client.get("/admin/invites", headers=_headers(admin_token)).json()
    assert invites[0]["status"] == "revoked"


def test_list_users_search_filter_and_pagination(auth_client):
    admin_token = _admin_token(auth_client)
    _create_user(auth_client, admin_token, "alice@example.com")
    _create_user(auth_client, admin_token, "bob@example.com")
    _create_user(auth_client, admin_token, "carol@example.com")

    searched = _list_users(auth_client, admin_token, "&q=ali")
    assert searched["total"] == 1
    assert searched["items"][0]["email"] == "alice@example.com"

    paged = _list_users(auth_client, admin_token, "&page=2&page_size=2")
    assert paged["total"] == 4
    assert paged["page"] == 2
    assert len(paged["items"]) == 2

    users_only = _list_users(auth_client, admin_token, "&role=user")
    assert users_only["total"] == 3

    never = _list_users(auth_client, admin_token, "&activity=never")
    # 建过账号后都登录过；这里只验证筛选参数生效且不报错
    assert never["total"] == 0


def test_user_detail_aggregates(auth_client):
    admin_token = _admin_token(auth_client)
    _create_user(auth_client, admin_token)
    user_id = _user_id(auth_client, admin_token, "user@example.com")

    response = auth_client.get(
        f"/admin/users/{user_id}", headers=_headers(admin_token)
    )

    assert response.status_code == 200
    detail = response.json()
    assert detail["email"] == "user@example.com"
    assert detail["invite_code"]
    assert detail["last_login_ip"]
    assert detail["daily_quota"] == 1_000_000
    assert detail["session_count"] == 0
    assert detail["message_count"] == 0
    assert detail["attachment_count"] == 0
    assert detail["remaining_tokens"] == detail["daily_quota"]


def test_change_role_and_logout_all(auth_client):
    admin_token = _admin_token(auth_client)
    user_token = _create_user(auth_client, admin_token)
    user_id = _user_id(auth_client, admin_token, "user@example.com")

    promoted = auth_client.patch(
        f"/admin/users/{user_id}",
        json={"role": "admin"},
        headers=_headers(admin_token),
    )
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "admin"

    demoted = auth_client.patch(
        f"/admin/users/{user_id}",
        json={"role": "user"},
        headers=_headers(admin_token),
    )
    assert demoted.status_code == 200
    assert demoted.json()["role"] == "user"

    kicked = auth_client.post(
        f"/admin/users/{user_id}/logout-all",
        headers=_headers(admin_token),
    )
    assert kicked.status_code == 204
    assert auth_client.get("/auth/me", headers=_headers(user_token)).status_code == 401

    # 强制下线不影响密码登录
    login = auth_client.post(
        "/auth/login",
        data={"username": "user@example.com", "password": "TestPass2026"},
    )
    assert login.status_code == 200


def test_cannot_change_own_role(auth_client):
    admin_token = _admin_token(auth_client)
    admin_id = _user_id(auth_client, admin_token, "admin@example.com")

    response = auth_client.patch(
        f"/admin/users/{admin_id}",
        json={"role": "user"},
        headers=_headers(admin_token),
    )

    assert response.status_code == 400


def test_invite_shows_used_by_and_audit_filters(auth_client):
    admin_token = _admin_token(auth_client)
    invite = auth_client.post(
        "/admin/invites", json={}, headers=_headers(admin_token)
    ).json()
    auth_client.post(
        "/auth/register",
        json={
            "email": "used@example.com",
            "password": "TestPass2026",
            "invite_code": invite["code"],
        },
    )

    invites = auth_client.get("/admin/invites", headers=_headers(admin_token)).json()
    assert invites[0]["used_by"] == ["used@example.com"]

    filtered = auth_client.get(
        "/admin/audit-logs?action=invite.create", headers=_headers(admin_token)
    ).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["action"] == "invite.create"

    by_actor = auth_client.get(
        "/admin/audit-logs?actor=admin@", headers=_headers(admin_token)
    ).json()
    assert by_actor["total"] == 1

    by_other = auth_client.get(
        "/admin/audit-logs?actor=nobody@", headers=_headers(admin_token)
    ).json()
    assert by_other["total"] == 0


def test_audit_logs_record_admin_actions(auth_client):
    admin_token = _admin_token(auth_client)
    invite = auth_client.post(
        "/admin/invites", json={}, headers=_headers(admin_token)
    ).json()
    auth_client.post(
        "/auth/register",
        json={
            "email": "user@example.com",
            "password": "TestPass2026",
            "invite_code": invite["code"],
        },
    )
    user_id = _user_id(auth_client, admin_token, "user@example.com")
    auth_client.patch(
        f"/admin/users/{user_id}",
        json={"is_active": False},
        headers=_headers(admin_token),
    )

    response = auth_client.get("/admin/audit-logs", headers=_headers(admin_token))

    assert response.status_code == 200
    data = response.json()
    assert data["total"] >= 2
    actions = [item["action"] for item in data["items"]]
    assert actions[0] == "user.disable"
    assert "invite.create" in actions
    assert data["items"][0]["actor_email"] == "admin@example.com"
    assert data["items"][0]["target_id"] == user_id
