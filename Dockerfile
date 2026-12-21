FROM python:3.12-slim

# 用和本地一致的 uv 版本，保证 uv.lock 行为一致
COPY --from=ghcr.io/astral-sh/uv:0.12.23 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# 先装依赖，利用 Docker 层缓存；此时项目源码还没复制
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN uv sync --frozen --no-dev

# 迁移文件进镜像，容器里可执行 uv run alembic upgrade head
COPY alembic.ini ./
COPY migrations ./migrations

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000

# 不用 root 跑；上传目录是 compose 里的绑定挂载，宿主机需要放行 UID 10001
# 先把 data 目录建好并改属主，命名卷首次初始化时会继承这个权限
RUN mkdir -p /app/data/uploads /app/data/logs \
    && useradd -r -u 10001 app \
    && chown -R app:app /app
USER app

CMD ["uvicorn", "yitong.main:app", "--host", "0.0.0.0", "--port", "8000"]
