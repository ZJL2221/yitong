"""检索相关的纯函数测试：不连数据库、不调模型。"""

import pytest

import yitong.rag.retrieve as retrieve_module
from yitong.rag.bm25 import tokenize
from yitong.rag.rerank import rerank_url
from yitong.rag.retrieve import RetrievalOptions, _rrf_fuse
from yitong.rag.settings import EmbeddingConfig


def test_tokenize_chinese_bigrams():
    assert tokenize("校训") == ["校训"]
    tokens = tokenize("重庆移通学院")
    assert "重庆" in tokens
    assert "移通" in tokens


def test_rrf_prefers_document_found_by_both_retrievers():
    vector_rank = [{"id": "a"}, {"id": "b"}]
    keyword_rank = [{"id": "b"}, {"id": "c"}]

    fused = _rrf_fuse([vector_rank, keyword_rank], 3)

    assert fused[0]["id"] == "b"
    assert fused[0]["score"] > fused[1]["score"]


def test_search_drops_low_score_vector_candidates(monkeypatch):
    """低于阈值的向量候选不进入结果，避免无关资料被挂成来源。"""
    monkeypatch.setattr(retrieve_module, "embed_texts", lambda texts, config: [[0.0] * 4])
    monkeypatch.setattr(
        retrieve_module,
        "vector_search",
        lambda vector, limit: [
            {"id": 1, "document_id": None, "text": "相关", "source": "a.md", "chunk": 0, "score": 0.8},
            {"id": 2, "document_id": None, "text": "无关", "source": "b.md", "chunk": 0, "score": 0.2},
        ],
    )

    options = RetrievalOptions(
        embedding=EmbeddingConfig(
            provider="ollama",
            model="bge-m3",
            base_url="http://127.0.0.1:11434",
            api_key=None,
            dim=4,
        ),
        rerank=None,
        hybrid_search=False,
        top_k=5,
        rerank_top_n=5,
        min_score=0.5,
    )

    results = retrieve_module.search("校训", options=options)

    assert [item["text"] for item in results] == ["相关"]


def test_rerank_url_accepts_full_endpoint():
    assert rerank_url("http://host:8082") == "http://host:8082/v1/rerank"
    assert rerank_url("http://host:8082/v1") == "http://host:8082/v1/rerank"
    assert rerank_url("http://host:8082/rerank") == "http://host:8082/rerank"


def test_search_refuses_when_rag_disabled():
    options = RetrievalOptions(
        embedding=EmbeddingConfig(
            provider="ollama",
            model="bge-m3",
            base_url="http://127.0.0.1:11434",
            api_key=None,
            dim=1024,
        ),
        rerank=None,
        hybrid_search=False,
        top_k=5,
        rerank_top_n=5,
        enabled=False,
    )

    with pytest.raises(RuntimeError, match="已关闭"):
        retrieve_module.search("校训", options=options)
