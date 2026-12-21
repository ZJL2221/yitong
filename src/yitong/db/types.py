"""向量列类型：PostgreSQL 用 pgvector，SQLite（测试）退化成文本。

为什么不直接用 pgvector 的 Python 包：入库和查询都按字符串传，
PG 端会自动转成 vector，这样少一个依赖，也不影响本地 SQLite 测试。
"""

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator, UserDefinedType

# 初始建表维度；首次写入或重建时按模型实际维度迁移
EMBEDDING_DIM = 1024


class VectorUDT(UserDefinedType):
    """建表时使用的列类型：vector(1024)。"""

    cache_ok = True

    def get_col_spec(self, **kw) -> str:
        return f"vector({EMBEDDING_DIM})"


class VectorCast(UserDefinedType):
    """查询时做 CAST(... AS vector)，维度由传入的字面量决定。"""

    cache_ok = True

    def get_col_spec(self, **kw) -> str:
        return "vector"


class VectorType(TypeDecorator):
    """列类型：PG 上是 vector，其他方言存文本。"""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(VectorUDT())
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            return value
        return "[" + ",".join(f"{float(item):.6f}" for item in value) + "]"


def to_pg_vector(values: list[float]) -> str:
    """把向量转成 pgvector 认的字面量字符串。"""
    return "[" + ",".join(f"{float(item):.6f}" for item in values) + "]"
