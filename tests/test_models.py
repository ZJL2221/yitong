"""模型列表接口测试：不依赖真实 Ollama。"""

import httpx
from fastapi.testclient import TestClient

import yitong.api.models as models_module
from yitong.main import app

client = TestClient(app)


class FakeResponse:
    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {"models": [{"name": "qwen3.5:4b"}, {"name": "bge-m3:latest"}]}


def test_list_models(monkeypatch):
    monkeypatch.setattr(models_module.httpx, "get", lambda url, timeout: FakeResponse())

    response = client.get("/models")

    assert response.status_code == 200
    assert response.json() == {
        "provider": "ollama",
        "models": ["qwen3.5:4b", "bge-m3:latest"],
        "base_url": "http://127.0.0.1:11434",
    }


def test_list_models_ollama_down(monkeypatch):
    def fail(url, timeout):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(models_module.httpx, "get", fail)

    response = client.get("/models")

    assert response.status_code == 503
