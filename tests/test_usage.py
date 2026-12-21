"""用量统计与配额拦截测试。"""

import pytest
from langchain_core.messages import AIMessage

import yitong.api.chat as chat_module
import yitong.api.chat_tools as chat_tools
from yitong.db.models import QuotaSettings, UsageDaily, User
from yitong.usage import today_key


class UsageModel:
    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        return AIMessage(
            content="这是测试回答",
            usage_metadata={"input_tokens": 120, "output_tokens": 30, "total_tokens": 150},
        )


@pytest.fixture(autouse=True)
def stub_retrieval(monkeypatch):
    monkeypatch.setattr(chat_tools, "search_documents", lambda query: [])
    monkeypatch.setattr(chat_tools, "search_web", lambda query: [])


@pytest.fixture
def usage_model(monkeypatch):
    monkeypatch.setattr(chat_module, "create_chat_model", lambda config, **kwargs: UsageModel())


def test_user_tokens_are_recorded(client_with_user, usage_model):
    client, db, user = client_with_user

    response = client.post("/chat", json={"message": "你好"})

    assert response.status_code == 200
    rows = db.query(UsageDaily).all()
    assert len(rows) == 1
    assert rows[0].user_id == user.id
    assert rows[0].day == today_key()
    assert rows[0].tokens == 150


def test_admin_is_not_counted(client_with_admin, usage_model):
    client, db, user = client_with_admin
    db.add(QuotaSettings(id=1, user_daily_tokens=1, site_daily_tokens=1))
    db.commit()

    response = client.post("/chat", json={"message": "管理员测试"})

    assert response.status_code == 200
    assert db.query(UsageDaily).count() == 0


def test_user_quota_hard_reject(client_with_user):
    client, db, user = client_with_user
    day = today_key()
    db.add(QuotaSettings(id=1, user_daily_tokens=100, site_daily_tokens=10_000))
    db.add(UsageDaily(user_id=user.id, day=day, tokens=100))
    db.commit()

    response = client.post("/chat", json={"message": "超过额度"})

    assert response.status_code == 429
    assert response.json()["detail"] == "今日免费额度已用尽，请明天再试"


def test_site_quota_hard_reject(client_with_user):
    client, db, user = client_with_user
    day = today_key()
    other = User(email="other@example.com", password_hash="not-used", role="user")
    db.add(other)
    db.commit()
    db.refresh(other)

    db.add(QuotaSettings(id=1, user_daily_tokens=1_000_000, site_daily_tokens=1000))
    db.add(UsageDaily(user_id=other.id, day=day, tokens=1000))
    db.commit()

    response = client.post("/chat", json={"message": "全站额度已满"})

    assert response.status_code == 429
    assert response.json()["detail"] == "今日免费额度已用尽，请明天再试"
