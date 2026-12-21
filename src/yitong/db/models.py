"""数据库表模型。"""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from yitong.db.base import Base
from yitong.db.types import VectorType


def _now() -> datetime:
    return datetime.now(UTC)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="user")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 最近一次登录的 IP，仅管理员排查问题时可见
    last_login_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # 改密码或禁用账号时 +1，旧 token 里的 ver 对不上就失效
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    sessions: Mapped[list["ChatSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Invite(Base):
    """注册邀请码：只发码，不发邮件；管理员可限次数、限邮箱、限时间。"""

    __tablename__ = "invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # 绑定邮箱后，只有这个邮箱能用；为空表示任何邮箱都可以
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    max_uses: Mapped[int] = mapped_column(Integer, default=1)
    used_count: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # 作废用软删除，保留记录方便审计
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class InviteRedemption(Base):
    """邀请码使用记录：哪个账号用了哪个码。

    单独一张表而不是在 users 上放 invite_id：invites 已经引用 users（created_by），
    再反向引用会形成外键环，SQLite 建表排序会出问题。
    """

    __tablename__ = "invite_redemptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    invite_id: Mapped[int] = mapped_column(
        ForeignKey("invites.id", ondelete="CASCADE"), index=True
    )
    # 一个账号只对应一次注册，所以 user_id 唯一
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AuditLog(Base):
    """管理员操作审计：只记管理动作，不记普通用户的聊天行为。"""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # 形如 user.disable / invite.create / model.delete
    action: Mapped[str] = mapped_column(String(50), index=True)
    target_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # JSON 字符串，放操作涉及的补充信息
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, index=True
    )


class ChatSession(Base):
    """一个会话，对应左侧「聊天记录」里的一行。"""

    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="新会话")
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )

    user: Mapped[User] = relationship(back_populates="sessions")
    messages: Mapped[list["Message"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class Message(Base):
    """会话里的一条消息，role 只有 user 与 assistant。"""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    # 助手消息的参考来源，JSON 字符串：[{type,title,url,snippet,score}]
    sources: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    session: Mapped[ChatSession] = relationship(back_populates="messages")


class Attachment(Base):
    """对话附件：只作为所属会话的检索资料，不和知识库混在一起。"""

    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # 发送后挂到对应的用户消息上；为空表示还没发送、属于本轮待发送附件
    message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), nullable=True, index=True
    )
    filename: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(1000), default="")
    # 解析出的纯文本路径：附件属于用户输入，回答时直接读它，不做检索
    text_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    size: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ModelProvider(Base):
    """模型供应商：一个端点一份密钥，下面挂多个模型。

    密钥从模型行上移到供应商行后，同一供应商再加模型不用重复填 Key；
    一个供应商也可以有多个模型，切换只改 is_default。
    """

    __tablename__ = "providers"

    id: Mapped[int] = mapped_column(primary_key=True)
    # 协议：openai 兼容或 ollama，决定用哪个 LangChain 客户端
    kind: Mapped[str] = mapped_column(String(20))
    # 预设标识：openai / deepseek / qwen / zhipu / kimi / ollama / custom
    preset: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(200))
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    models: Mapped[list["ModelCatalog"]] = relationship(
        back_populates="provider_row", cascade="all, delete-orphan"
    )


class ModelCatalog(Base):
    """管理员维护的模型目录；全局只有一个 is_default。"""

    __tablename__ = "model_catalog"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_id: Mapped[int] = mapped_column(
        ForeignKey("providers.id", ondelete="CASCADE"), index=True
    )
    model_name: Mapped[str] = mapped_column(String(200))
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    # 每个模型单独配置深度思考，换模型时沿用该模型自己的设置
    thinking_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    thinking_effort: Mapped[str] = mapped_column(String(10), default="high")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    provider_row: Mapped[ModelProvider] = relationship(back_populates="models")


class UserSettings(Base):
    """每个用户一行：语言、外观，以及联网搜索这类对话偏好。"""

    __tablename__ = "user_settings"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    language: Mapped[str] = mapped_column(String(10), default="zh")
    theme: Mapped[str] = mapped_column(String(20), default="light")
    # 基础字号，前端按 15px 为 1 倍缩放
    font_size: Mapped[int] = mapped_column(Integer, default=18)
    # 联网搜索开关：跟着账号走，换设备也保持
    web_search: Mapped[bool] = mapped_column(Boolean, default=False)
    # 用户自己选的模型；为空时用全局默认模型
    model_id: Mapped[int | None] = mapped_column(
        ForeignKey("model_catalog.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class RetrievalModel(Base):
    """检索模型预设：向量模型与重排模型共用一张表，用 kind 区分。

    Ollama 不需要 Key；OpenAI 兼容服务可能需要。维度只对向量模型有意义，
    由管理员添加时探测并保存，重建索引时用它迁移 chunks.embedding 列。
    """

    __tablename__ = "retrieval_models"

    id: Mapped[int] = mapped_column(primary_key=True)
    # embedding / rerank
    kind: Mapped[str] = mapped_column(String(20), index=True)
    # 模型 ID，例如 text-embedding-3-small
    name: Mapped[str] = mapped_column(String(200))
    # ollama / openai（OpenAI 兼容，含 llama.cpp、Jina、Cohere 等）
    provider: Mapped[str] = mapped_column(String(20), default="ollama")
    # 留空时向量模型回退到 YITONG_OLLAMA_BASE_URL
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 向量维度；重排模型为空
    dim: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class RagSettings(Base):
    """全局检索配置，只有一行（id=1）。"""

    __tablename__ = "rag_settings"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    # RAG 总开关：关闭后不检索知识库，文档相关操作也停用
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # 旧字段保留作兼容回退；有 model_id 时以检索模型表为准
    embedding_model: Mapped[str] = mapped_column(String(100), default="")
    rerank_model: Mapped[str] = mapped_column(
        String(100), default="qllama/bge-reranker-v2-m3:latest"
    )
    rerank_base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    embedding_model_id: Mapped[int | None] = mapped_column(
        ForeignKey("retrieval_models.id", ondelete="SET NULL"), nullable=True
    )
    rerank_model_id: Mapped[int | None] = mapped_column(
        ForeignKey("retrieval_models.id", ondelete="SET NULL"), nullable=True
    )
    # 切片参数：改了就与已建索引不一致，需要重建
    chunk_size: Mapped[int] = mapped_column(Integer, default=600)
    chunk_overlap: Mapped[int] = mapped_column(Integer, default=80)
    # 当前索引是用哪组配置建出来的；与实时配置不同就提示重建
    index_signature: Mapped[str | None] = mapped_column(String(500), nullable=True)
    index_dim: Mapped[int | None] = mapped_column(Integer, nullable=True)
    indexed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # idle / running / done / partial / failed
    reindex_status: Mapped[str] = mapped_column(String(20), default="idle")
    reindex_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    reindex_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reindex_finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    hybrid_search: Mapped[bool] = mapped_column(Boolean, default=False)
    top_k: Mapped[int] = mapped_column(Integer, default=5)
    rerank_top_n: Mapped[int] = mapped_column(Integer, default=15)


class Document(Base):
    """管理员上传的文档。

    一条记录对应一个文件，状态按 pending → processing → done/failed 流转。
    batch_id 把同一次上传的文件归为一组，用于计算本次进度。
    """

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[str] = mapped_column(String(32), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    rel_path: Mapped[str] = mapped_column(String(1000), unique=True, index=True)
    stored_path: Mapped[str] = mapped_column(String(1000))
    size: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 软删除：列表不再显示，但 chunks 保留，检索不受影响；
    # 下次重建索引会清空 chunks，被删文档才真正从向量库消失。
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class Chunk(Base):
    """文档切片：正文、向量、关键词检索用的 bigram 文本。

    公网部署要多 worker，进程内嵌的向量库有并发和一致性风险，
    所以正文、向量和 bigram 文本统一放在 PostgreSQL + pgvector。
    """

    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_chunk_doc_index"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, default=0)
    # 冗余一份来源路径，检索时不用再 join documents
    source: Mapped[str] = mapped_column(String(1000))
    content: Mapped[str] = mapped_column(Text)
    # 空格分隔的 bigram，供 PostgreSQL 全文检索使用
    search_text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[str] = mapped_column(VectorType())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AgentSettings(Base):
    """智能体个性化配置，全局单行（id=1）。"""

    __tablename__ = "agent_settings"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    system_prompt: Mapped[str] = mapped_column(Text, default="")
    long_term_memory: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class QuotaSettings(Base):
    """用量配额，全局单行（id=1）。管理员账号不受额度限制。"""

    __tablename__ = "quota_settings"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    user_daily_tokens: Mapped[int] = mapped_column(Integer, default=1_000_000)
    site_daily_tokens: Mapped[int] = mapped_column(Integer, default=10_000_000)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class UsageDaily(Base):
    """按用户、按北京时间自然日累计的 token 用量；管理员不写入。"""

    __tablename__ = "usage_daily"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_usage_user_day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[str] = mapped_column(String(10), index=True)
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class ContextSettings(Base):
    """上下文管理，全局单行（id=1）。"""

    __tablename__ = "context_settings"

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    max_input_tokens: Mapped[int] = mapped_column(Integer, default=8000)
    max_context_tokens: Mapped[int] = mapped_column(Integer, default=32000)
    max_history_tokens: Mapped[int] = mapped_column(Integer, default=6000)
    max_output_tokens: Mapped[int] = mapped_column(Integer, default=4096)
    # 本轮待发送附件最多占用的 token
    attachment_tokens: Mapped[int] = mapped_column(Integer, default=8000)
    # 工具检索结果最多占用的 token
    retrieval_tokens: Mapped[int] = mapped_column(Integer, default=5000)
    # 长期记忆最多占用的 token
    long_term_memory_tokens: Mapped[int] = mapped_column(Integer, default=2000)
    # 工具调用最多轮数
    tool_max_rounds: Mapped[int] = mapped_column(Integer, default=3)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class McpServer(Base):
    """远程 MCP 服务。当前只接 Tavily，字段保持通用。"""

    __tablename__ = "mcp_servers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), default="MCP 服务")
    base_url: Mapped[str] = mapped_column(String(500))
    api_key_encrypted: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=20)
    # 最近一次连接状态：unknown / ok / error
    last_status: Mapped[str] = mapped_column(String(20), default="unknown")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )


class McpTool(Base):
    """MCP 工具缓存：只用于展示和选择，不在每轮对话里重新拉取。"""

    __tablename__ = "mcp_tools"
    __table_args__ = (
        UniqueConstraint("server_id", "name", name="uq_mcp_tool_server_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    server_id: Mapped[int] = mapped_column(
        ForeignKey("mcp_servers.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_schema: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SecurityEvent(Base):
    """安全事件：风险输入、拦截、泄露、工具异常，供管理员排查。"""

    __tablename__ = "security_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(50), index=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, index=True
    )
