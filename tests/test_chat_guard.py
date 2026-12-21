"""未登录访问 /chat 应返回 401。"""

from fastapi.testclient import TestClient

from yitong.main import app

client = TestClient(app)


def test_chat_requires_login():
    response = client.post("/chat", json={"message": "你好"})

    assert response.status_code == 401
