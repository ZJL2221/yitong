"""第一条测试：确认 /health 能返回 200 和 ok。"""

from fastapi.testclient import TestClient

from yitong.main import app

client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["x-request-id"]
