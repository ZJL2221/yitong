"""用量配额接口测试。"""

from yitong.usage import add_user_tokens, today_key


def test_default_quotas(client_with_admin):
    client, db, user = client_with_admin

    response = client.get("/admin/quotas")

    assert response.status_code == 200
    data = response.json()
    assert data["user_daily_tokens"] == 1_000_000
    assert data["site_daily_tokens"] == 10_000_000


def test_update_quotas_persists(client_with_admin):
    client, db, user = client_with_admin

    updated = client.put(
        "/admin/quotas",
        json={"user_daily_tokens": 2_000_000, "site_daily_tokens": 20_000_000},
    )
    again = client.get("/admin/quotas")

    assert updated.status_code == 200
    assert again.json()["user_daily_tokens"] == 2_000_000
    assert again.json()["site_daily_tokens"] == 20_000_000


def test_quota_must_be_positive(client_with_admin):
    client, db, user = client_with_admin

    response = client.put("/admin/quotas", json={"user_daily_tokens": 0})

    assert response.status_code == 422


def test_normal_user_forbidden(client_with_user):
    client, db, user = client_with_user

    assert client.get("/admin/quotas").status_code == 403
    assert client.put("/admin/quotas", json={"user_daily_tokens": 1}).status_code == 403
    assert client.get("/admin/quotas/usage").status_code == 403


def test_usage_today(client_with_admin):
    client, db, user = client_with_admin
    add_user_tokens(db, user.id, today_key(), 1234)
    db.commit()

    response = client.get("/admin/quotas/usage")

    assert response.status_code == 200
    data = response.json()
    assert data["day"] == today_key()
    assert data["site_tokens"] == 1234
    assert data["user_count"] == 1
    assert data["users"][0]["email"] == "admin@example.com"
    assert data["users"][0]["tokens"] == 1234
