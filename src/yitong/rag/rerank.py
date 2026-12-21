"""重排调用：兼容 /v1/rerank 的服务，Key 可选。

Ollama 供应商不需要 Key；OpenAI 兼容服务（llama.cpp、Jina、Cohere 等）
在配置了 Key 时会带上 Authorization。
"""

import httpx

from yitong.rag.settings import RerankConfig


def rerank_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    # 支持三种写法：host、host/v1、host/v1/rerank 或 host/rerank
    if base.endswith("/rerank"):
        return base
    if base.endswith("/v1"):
        return base + "/rerank"
    return base + "/v1/rerank"


def rerank_scores(
    query: str, documents: list[str], config: RerankConfig
) -> list[tuple[int, float]]:
    """返回 (候选序号, 相关度)，按服务返回原样交给调用方排序。"""
    if not documents:
        return []

    headers: dict[str, str] = {}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"

    try:
        response = httpx.post(
            rerank_url(config.base_url),
            json={
                "model": config.model,
                "query": query,
                "documents": documents,
                "top_n": len(documents),
            },
            headers=headers,
            timeout=15.0,
        )
    except httpx.HTTPError as exc:
        raise ValueError(f"无法连接重排服务：{exc}") from exc

    if response.status_code >= 400:
        detail = response.text.strip().replace("\n", " ")[:300]
        raise ValueError(f"重排服务返回 {response.status_code}：{detail or '无错误信息'}")

    results = response.json().get("results") or []
    scores: list[tuple[int, float]] = []
    for entry in results:
        index = int(entry.get("index", -1))
        if 0 <= index < len(documents):
            value = entry.get("relevance_score", entry.get("score", 0))
            scores.append((index, float(value)))
    return scores
