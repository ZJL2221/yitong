"""检索运行时配置：把 rag_settings 与 retrieval_models 解析成可调用的配置。

向量模型与重排模型都可以来自表里的预设；没有预设时回退到旧字段，保证升级前的
配置继续可用。切片参数、维度与索引签名也在这里统一计算，供上传、检索和重建索引共用。
"""

from dataclasses import dataclass, replace

from yitong.config import settings
from yitong.db.models import RagSettings, RetrievalModel
from yitong.security.crypto import decrypt_secret

DEFAULT_RERANK_MODEL = "qllama/bge-reranker-v2-m3:latest"


@dataclass(frozen=True)
class EmbeddingConfig:
    """一次向量化请求需要的全部信息。"""

    provider: str
    model: str
    base_url: str | None
    api_key: str | None
    dim: int | None = None


@dataclass(frozen=True)
class RerankConfig:
    """一次重排请求需要的全部信息。"""

    provider: str
    model: str
    base_url: str
    api_key: str | None


@dataclass(frozen=True)
class RetrievalRuntime:
    enabled: bool
    embedding: EmbeddingConfig
    rerank: RerankConfig | None
    chunk_size: int
    chunk_overlap: int
    hybrid_search: bool
    top_k: int
    rerank_top_n: int
    min_score: float
    index_signature: str | None
    index_dim: int | None
    needs_reindex: bool


def read_row(db) -> RagSettings:
    """读取检索配置；没有记录时返回带默认值的对象，不写库。"""
    row = db.get(RagSettings, 1)
    if row is not None:
        return row

    return RagSettings(
        id=1,
        enabled=False,
        embedding_model=settings.embedding_model,
        rerank_model=DEFAULT_RERANK_MODEL,
        rerank_base_url=None,
        embedding_model_id=None,
        rerank_model_id=None,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        hybrid_search=False,
        top_k=settings.retrieval_top_k,
        rerank_top_n=15,
        # 还没建过索引，维度未知；不要用 1024 兜底冒充已配置的模型
        index_dim=None,
    )


def _decrypt(value: str | None) -> str | None:
    return decrypt_secret(value) if value else None


def _embedding_from_row(db, row: RagSettings) -> EmbeddingConfig:
    model_row = db.get(RetrievalModel, row.embedding_model_id) if row.embedding_model_id else None
    if model_row is not None:
        provider = model_row.provider or "ollama"
        base_url = model_row.base_url or (
            settings.ollama_base_url if provider == "ollama" else None
        )
        return EmbeddingConfig(
            provider=provider,
            model=model_row.name,
            base_url=base_url,
            api_key=_decrypt(model_row.api_key_encrypted),
            dim=model_row.dim,
        )

    # 升级前的旧配置：向量一直走 Ollama
    return EmbeddingConfig(
        provider="ollama",
        model=row.embedding_model or settings.embedding_model,
        base_url=settings.ollama_base_url,
        api_key=None,
        # 没建过索引时维度就是未知，不要用 1024 兜底，否则界面会显示不存在的模型信息
        dim=row.index_dim,
    )


def _rerank_from_row(db, row: RagSettings) -> RerankConfig | None:
    model_row = db.get(RetrievalModel, row.rerank_model_id) if row.rerank_model_id else None
    if model_row is not None:
        if not model_row.base_url:
            return None
        return RerankConfig(
            provider=model_row.provider or "openai",
            model=model_row.name,
            base_url=model_row.base_url,
            api_key=_decrypt(model_row.api_key_encrypted),
        )

    if row.rerank_base_url:
        return RerankConfig(
            provider="openai",
            model=row.rerank_model or DEFAULT_RERANK_MODEL,
            base_url=row.rerank_base_url,
            api_key=None,
        )
    return None


def compute_signature(
    embedding: EmbeddingConfig, chunk_size: int, chunk_overlap: int
) -> str:
    """索引签名：只包含会影响向量内容的参数，Base URL 和 Key 不参与。"""
    dim = embedding.dim or 0
    return f"{embedding.model}|{embedding.provider}|{dim}|{chunk_size}|{chunk_overlap}"


def read_runtime(db) -> RetrievalRuntime:
    row = read_row(db)
    embedding = _embedding_from_row(db, row)
    chunk_size = row.chunk_size or settings.chunk_size
    chunk_overlap = row.chunk_overlap if row.chunk_overlap is not None else settings.chunk_overlap
    index_dim = row.index_dim
    # 模型没声明维度时按索引实际维度算签名，否则重建后会被一直判定成「需要重建」
    current = compute_signature(
        replace(embedding, dim=embedding.dim or index_dim), chunk_size, chunk_overlap
    )
    # 空库还没有索引时不做维度比对：列会在首次写入前自动迁移
    dim_mismatch = (
        bool(embedding.dim) and index_dim is not None and embedding.dim != index_dim
    )
    needs_reindex = dim_mismatch or bool(
        row.index_signature and row.index_signature != current
    )

    return RetrievalRuntime(
        enabled=bool(row.enabled) if row.enabled is not None else False,
        embedding=embedding,
        rerank=_rerank_from_row(db, row),
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        hybrid_search=bool(row.hybrid_search),
        top_k=row.top_k or settings.retrieval_top_k,
        rerank_top_n=row.rerank_top_n or 15,
        min_score=settings.retrieval_min_score,
        index_signature=row.index_signature,
        index_dim=index_dim,
        needs_reindex=needs_reindex,
    )
