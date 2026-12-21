"""模型选择配置：运行时可以按目录条目传入。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelConfig:
    provider: str
    model: str
    base_url: str | None = None
    api_key: str | None = None
    temperature: float | None = None
    thinking_enabled: bool = False
    thinking_effort: str = "high"
