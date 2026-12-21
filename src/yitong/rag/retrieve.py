"""检索：向量 + 关键词混合，可选重排。

流程：
1. 向量检索拿候选（PostgreSQL + pgvector 的余弦距离）
2. 开启混合检索时，再用全文检索拿候选（正文预先切成 bigram，规避中文分词）
3. 两路结果用 RRF（倒数排名融合）合并
4. 配置了重排服务时，把候选交给 /v1/rerank 精排；失败就退回融合顺序
"""

import logging
from dataclasses import dataclass

from sqlalchemy.exc import SQLAlchemyError

from yitong.config import settings
from yitong.db.session import SessionLocal
from yitong.rag.embed import embed_texts
from yitong.rag.rerank import rerank_scores
from yitong.rag.settings import EmbeddingConfig, RerankConfig, read_runtime
from yitong.rag.store import chunk_neighbors, keyword_search, vector_search

logger = logging.getLogger(__name__)

RRF_K = 60

# 配置与索引不一致时直接报错，避免用错模型检索或写出维度不匹配的向量
NOT_READY = "向量模型或切片参数已修改，请管理员在「文档」面板重建索引后再试"


@dataclass
class RetrievalOptions:
    embedding: EmbeddingConfig
    rerank: RerankConfig | None
    hybrid_search: bool
    top_k: int
    rerank_top_n: int
    # 向量候选的最低余弦相似度；0 表示不过滤
    min_score: float = 0.0
    needs_reindex: bool = False
    enabled: bool = True


def load_options() -> RetrievalOptions:
    """读运行时配置；数据库还没初始化时退回配置文件默认值。"""
    fallback = RetrievalOptions(
        embedding=EmbeddingConfig(
            provider="ollama",
            model=settings.embedding_model,
            base_url=settings.ollama_base_url,
            api_key=None,
            dim=None,
        ),
        rerank=None,
        hybrid_search=False,
        top_k=settings.retrieval_top_k,
        rerank_top_n=15,
        min_score=settings.retrieval_min_score,
        needs_reindex=False,
        enabled=False,
    )

    try:
        with SessionLocal() as db:
            runtime = read_runtime(db)
            return RetrievalOptions(
                embedding=runtime.embedding,
                rerank=runtime.rerank,
                hybrid_search=runtime.hybrid_search,
                top_k=runtime.top_k,
                rerank_top_n=runtime.rerank_top_n,
                min_score=runtime.min_score,
                needs_reindex=runtime.needs_reindex,
                enabled=runtime.enabled,
            )
    except SQLAlchemyError as exc:
        logger.info("读取检索设置失败，使用默认值：%s", exc)
        return fallback


def _vector_candidates(query: str, embedding: EmbeddingConfig, n: int) -> list[dict]:
    vector = embed_texts([query], embedding)[0]
    return vector_search(vector, n)


def _rrf_fuse(rank_lists: list[list[dict]], limit: int) -> list[dict]:
    """倒数排名融合：两路都排在前面的片段得分最高，不需要统一量纲。"""
    merged: dict[str, dict] = {}
    scores: dict[str, float] = {}

    for items in rank_lists:
        for rank, item in enumerate(items):
            key = str(item["id"])
            merged.setdefault(key, item)
            scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + rank + 1)

    ordered = sorted(merged.values(), key=lambda item: scores[str(item["id"])], reverse=True)
    ordered = ordered[:limit]
    for item in ordered:
        item["score"] = round(scores[str(item["id"])], 4)
    return ordered


def _rerank(query: str, items: list[dict], options: RetrievalOptions) -> list[dict] | None:
    """调用兼容 /v1/rerank 的服务；没配置或失败就返回 None。"""
    if not items or not options.rerank:
        return None

    try:
        ranked = rerank_scores(query, [item["text"] for item in items], options.rerank)
    except Exception as exc:
        logger.warning("重排服务调用失败，跳过重排：%s", exc)
        return None

    if not ranked:
        return None

    ordered: list[dict] = []
    for index, score in sorted(ranked, key=lambda item: item[1], reverse=True):
        if 0 <= index < len(items):
            item = dict(items[index])
            item["score"] = round(score, 4)
            ordered.append(item)
    return ordered or None


def _attach_neighbors(items: list[dict]) -> None:
    """给最终片段补上前后各一段原文，方便前端展示上下文。"""
    by_doc: dict[int, set[int]] = {}
    for item in items:
        document_id = item.get("document_id")
        if document_id is None:
            continue
        index = int(item.get("chunk") or 0)
        by_doc.setdefault(int(document_id), set()).update({index - 1, index + 1})

    cache: dict[int, dict[int, str]] = {}
    for document_id, indexes in by_doc.items():
        try:
            cache[document_id] = chunk_neighbors(document_id, indexes)
        except Exception as exc:
            logger.warning("读取片段上下文失败：%s", exc)
            cache[document_id] = {}

    for item in items:
        document_id = item.get("document_id")
        if document_id is None:
            continue
        index = int(item.get("chunk") or 0)
        texts = cache.get(int(document_id), {})
        item["before"] = texts.get(index - 1)
        item["after"] = texts.get(index + 1)


def search(
    query: str,
    top_k: int | None = None,
    options: RetrievalOptions | None = None,
) -> list[dict]:
    """返回片段列表，每项含 text / source / chunk / score / before / after。"""
    opts = options or load_options()
    if not opts.enabled:
        raise RuntimeError("知识库检索已关闭")
    if opts.needs_reindex:
        raise RuntimeError(NOT_READY)

    limit = top_k or opts.top_k
    use_rerank = bool(opts.rerank)
    candidate_n = max(limit, opts.rerank_top_n) if (opts.hybrid_search or use_rerank) else limit

    vector_items = _vector_candidates(query, opts.embedding, candidate_n)
    if opts.min_score > 0:
        # 只过滤向量候选：关键词命中是词面证据，RRF 分数量纲不同，不能共用阈值
        vector_items = [
            item for item in vector_items if float(item.get("score") or 0) >= opts.min_score
        ]

    if opts.hybrid_search:
        keyword_items = keyword_search(query, candidate_n)
        candidates = _rrf_fuse([vector_items, keyword_items], candidate_n)
    else:
        candidates = vector_items

    reranked = _rerank(query, candidates, opts)
    if reranked:
        candidates = reranked

    results = candidates[:limit]
    _attach_neighbors(results)
    return results
