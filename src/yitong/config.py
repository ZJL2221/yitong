"""应用配置：从环境变量和 .env 读取。"""

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 开发默认密钥：生产环境（非 dev/test/local）原样使用会直接拒绝启动
DEV_JWT_SECRET = "dev-only-change-me-32-bytes-minimum"
DEV_MODEL_KEY_SECRET = "dev-only-model-key-secret-change-me"
NON_PRODUCTION_ENVS = {"dev", "test", "local"}


class Settings(BaseSettings):
    """所有配置集中在这里，避免代码里散落 os.getenv。"""

    model_config = SettingsConfigDict(
        env_file=".env",        # 本地开发读 .env
        env_prefix="YITONG_",   # 环境变量统一加前缀，避免和系统变量冲突
        extra="ignore",         # .env 里有多余的键也不报错
    )

    app_name: str = "易通"
    env: str = "dev"
    debug: bool = False

    # 数据库：向量检索依赖 pgvector，只支持 PostgreSQL。
    # 默认值与 .env.example、compose 保持一致，缺配置时直接连不上，
    # 而不是静默降级到不支持向量检索的 SQLite
    database_url: str = "postgresql+psycopg://yitong:yitong_dev@127.0.0.1:5432/yitong"

    # JWT：至少 32 字节；生产环境用 secrets.token_hex(32) 生成
    jwt_secret: SecretStr = SecretStr(DEV_JWT_SECRET)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # 模型 API Key 的加密主密钥；上线必须换
    model_key_secret: SecretStr = SecretStr(DEV_MODEL_KEY_SECRET)

    # 部署安全
    # 前后端同源部署留空；跨域时填逗号分隔的来源，例如 https://a.example.com
    cors_origins: str = ""
    # 只有确认请求经过自己的反向代理时才信任 X-Forwarded-For，否则客户端可以伪造 IP
    trust_forwarded_for: bool = False

    # 登录与注册限流：登录按 IP + 邮箱统计失败次数，注册按 IP 统计尝试次数
    login_max_failures: int = 5
    login_window_minutes: int = 5
    register_max_per_hour: int = 30

    # 日志落盘：留空只写 stdout；容器里建议指向持久化目录
    log_dir: str = ""
    log_max_mb: int = 20
    log_backup_count: int = 7

    # 安全事件保留天数；启动时清理一次，0 表示一直保留
    security_event_retention_days: int = 90

    # RAG：向量模型；向量和关键词索引都存在 PostgreSQL
    # 默认留空：新装环境不预置任何模型，由管理员在检索设置里添加并选择
    embedding_model: str = ""
    chunk_size: int = 600
    chunk_overlap: int = 80
    retrieval_top_k: int = 5
    # 向量候选的最低余弦相似度；低于它的片段不进上下文，避免无关资料硬挂来源
    retrieval_min_score: float = 0.35

    # 文档上传：原文件落盘位置与单文件大小上限
    upload_dir: str = "data/uploads"
    max_upload_mb: int = 20

    # 采样温度：模型没有单独配置时使用
    temperature: float = 0.2

    # 本地 Ollama：对话模型与向量模型都在管理后台添加，这里只放连接参数
    ollama_base_url: str = "http://127.0.0.1:11434"
    # 上下文窗口：RAG 提示较长，Ollama 默认的 2048 会截断并导致空回答
    ollama_num_ctx: int = 32768
    # 默认关闭思考模式：校园问答追求响应速度，可在单个模型上开启
    ollama_reasoning: bool = False

    # 云端 OpenAI 兼容接口（用到时再填）
    openai_base_url: str | None = None
    openai_api_key: SecretStr | None = None

    # 请求控制
    request_timeout: float = 60.0
    max_retries: int = 2
    # 每个普通用户每分钟最多请求次数；管理员不受限
    rate_limit_per_minute: int = 20

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @model_validator(mode="after")
    def _reject_insecure_production(self) -> "Settings":
        """生产环境不允许沿用开发默认密钥，启动时直接报错而不是带病运行。"""
        if self.env.lower() in NON_PRODUCTION_ENVS:
            return self

        problems: list[str] = []
        if self.jwt_secret.get_secret_value() == DEV_JWT_SECRET:
            problems.append("YITONG_JWT_SECRET 仍是开发默认值")
        elif len(self.jwt_secret.get_secret_value().encode("utf-8")) < 32:
            problems.append("YITONG_JWT_SECRET 至少需要 32 字节")
        if self.model_key_secret.get_secret_value() == DEV_MODEL_KEY_SECRET:
            problems.append("YITONG_MODEL_KEY_SECRET 仍是开发默认值")

        if problems:
            raise ValueError("生产环境密钥不安全：" + "；".join(problems))
        return self


settings = Settings()
