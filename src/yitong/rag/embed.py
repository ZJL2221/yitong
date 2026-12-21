"""向量化：支持 Ollama 与 OpenAI 兼容的云端 / 自建接口。

地址、模型与 Key 都来自检索配置；Key 为 None 时不发 Authorization，
所以 Ollama 这类本地服务不需要填写 Key。
"""

import httpx

from yitong.rag.settings import EmbeddingConfig


def _base_url(config: EmbeddingConfig) -> str:
    if not config.base_url:
        raise ValueError("向量模型没有配置 Base URL")
    return config.base_url.rstrip("/")


def _ollama_url(base: str) -> str:
    return base + "/api/embed"


def _openai_url(base: str) -> str:
    # 兼容用户填 https://api.x.com 或 https://api.x.com/v1 两种写法
    return base + ("/embeddings" if base.endswith("/v1") else "/v1/embeddings")


def _request_vectors(texts: list[str], config: EmbeddingConfig) -> list[list[float]]:
    base = _base_url(config)
    headers: dict[str, str] = {}
    payload: dict = {"model": config.model, "input": texts}

    if config.provider == "ollama":
        url = _ollama_url(base)
    else:
        url = _openai_url(base)
        if config.api_key:
            headers["Authorization"] = f"Bearer {config.api_key}"
        # OpenAI 3 系列支持显式指定维度；其他兼容服务可能不认这个字段
        if config.dim:
            payload["dimensions"] = config.dim

    try:
        response = httpx.post(url, json=payload, headers=headers, timeout=120.0)
    except httpx.HTTPError as exc:
        raise ValueError(f"无法连接向量服务：{exc}") from exc

    if response.status_code >= 400:
        detail = response.text.strip().replace("\n", " ")[:300]
        raise ValueError(f"向量服务返回 {response.status_code}：{detail or '无错误信息'}")

    data = response.json()
    if config.provider == "ollama":
        vectors = data.get("embeddings") or []
    else:
        rows = sorted(data.get("data") or [], key=lambda item: item.get("index", 0))
        vectors = [row.get("embedding") or [] for row in rows]

    if len(vectors) != len(texts):
        raise ValueError(f"向量数量不匹配：请求 {len(texts)} 条，返回 {len(vectors)} 条")
    if any(not vector for vector in vectors):
        raise ValueError("向量服务返回了空向量")
    widths = {len(vector) for vector in vectors}
    if len(widths) > 1:
        raise ValueError("同一个批次返回了不同维度的向量")
    return vectors


def embed_texts(texts: list[str], config: EmbeddingConfig) -> list[list[float]]:
    """把一批文本变成向量；配置里给了维度时校验返回值。"""
    if not texts:
        return []

    vectors = _request_vectors(texts, config)
    actual = len(vectors[0])
    if config.dim and actual != config.dim:
        raise ValueError(f"向量模型返回 {actual} 维，与配置的 {config.dim} 维不一致")
    return vectors


def probe_dimension(config: EmbeddingConfig) -> int:
    """探测模型的真实维度：添加模型与重建索引时使用。

    OpenAI 3 系列这类支持自定义维度的服务，会把配置里的 dim 一起发过去，
    所以返回的就是用户要的维度。
    """
    vectors = _request_vectors(["dimension probe"], config)
    return len(vectors[0])
