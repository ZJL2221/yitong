"""限流测试：普通用户按分钟拦截，管理员放行。"""

import pytest
from langchain_core.messages import AIMessage

import yitong.api.chat as chat_module
import yitong.api.chat_tools as chat_tools
from yitong.config import settings


class FakeModel:
    def invoke(self, messages):
        return AIMessage(content="这是测试回答")


@pytest.fixture(autouse=True)
def stub_retrieval(monkeypatch):
    monkeypatch.setattr(chat_tools, "search_documents", lambda query: [])
    monkeypatch.setattr(chat_tools, "search_web", lambda query: [])


@pytest.fixture
def fake_model(monkeypatch):
    monkeypatch.setattr(chat_module, "create_chat_model", lambda config, **kwargs: FakeModel())


def test_normal_user_is_rate_limited(client_with_user, fake_model, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_minute", 2)
    client, db, user = client_with_user

    assert client.post("/chat", json={"message": "第一次"}).status_code == 200
    assert client.post("/chat", json={"message": "第二次"}).status_code == 200

    blocked = client.post("/chat", json={"message": "第三次"})

    assert blocked.status_code == 429
    assert blocked.json()["detail"] == "请求过于频繁，请稍后再试"
    assert blocked.headers["retry-after"] == "60"


def test_admin_is_not_rate_limited(client_with_admin, fake_model, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_minute", 1)
    client, db, user = client_with_admin

    assert client.post("/chat", json={"message": "管理员第一次"}).status_code == 200
    assert client.post("/chat", json={"message": "管理员第二次"}).status_code == 200
