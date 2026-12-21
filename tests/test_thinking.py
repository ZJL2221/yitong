"""深度思考参数透传测试：不连真实模型。"""

import langchain_openai

from yitong.provider.factory import create_chat_model
from yitong.provider.schema import ModelConfig


def _deepseek_config() -> ModelConfig:
    return ModelConfig(
        provider="deepseek",
        model="deepseek-flash",
        base_url="https://api.deepseek.com/v1",
        api_key="test-key",
    )


def test_deepseek_thinking_enabled(monkeypatch):
    captured: dict = {}

    class StubChatOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(langchain_openai, "ChatOpenAI", StubChatOpenAI)

    create_chat_model(
        _deepseek_config(),
        max_tokens=512,
        thinking=True,
        reasoning_effort="max",
    )

    assert captured["extra_body"] == {"thinking": {"type": "enabled"}}
    assert captured["reasoning_effort"] == "max"


def test_deepseek_thinking_disabled(monkeypatch):
    captured: dict = {}

    class StubChatOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(langchain_openai, "ChatOpenAI", StubChatOpenAI)

    create_chat_model(
        _deepseek_config(),
        max_tokens=512,
        thinking=False,
        reasoning_effort="max",
    )

    assert captured["extra_body"] == {"thinking": {"type": "disabled"}}
    assert "reasoning_effort" not in captured


def test_non_deepseek_does_not_send_thinking(monkeypatch):
    captured: dict = {}

    class StubChatOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(langchain_openai, "ChatOpenAI", StubChatOpenAI)

    create_chat_model(
        ModelConfig(
            provider="openai",
            model="gpt-test",
            base_url="https://example.com/v1",
            api_key="test-key",
        ),
        thinking=True,
        reasoning_effort="high",
    )

    assert "extra_body" not in captured
    assert "reasoning_effort" not in captured
