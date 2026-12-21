"""Alembic 运行环境：连接串和表定义都取自应用本身。

- 连接串：YITONG_DATABASE_URL（或 .env），不写进 alembic.ini
- 表定义：yitong.db.models，autogenerate 时用它和真实库对比
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from yitong.config import settings
from yitong.db import models  # noqa: F401  导入后 Base.metadata 里才有表
from yitong.db.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# 直接传字符串，绕开 configparser 对 % 的转义问题（密码里常有 %）
database_url = settings.database_url

# chunks 上这两个索引是手写 DDL 建的（HNSW 和表达式 GIN），
# models.py 里表达不出来；不排除的话 autogenerate 会反复生成删除语句。
_MANUAL_INDEXES = {"ix_chunks_embedding", "ix_chunks_fts"}


def _include_object(object_, name, type_, reflected, compare_to) -> bool:
    if type_ == "index" and name in _MANUAL_INDEXES:
        return False
    return True


def run_migrations_offline() -> None:
    """离线模式：只把 SQL 打印出来，不连数据库（alembic upgrade head --sql）。"""
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        include_object=_include_object,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(database_url, poolclass=pool.NullPool)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            include_object=_include_object,
        )

        with context.begin_transaction():
            context.run_migrations()

    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
