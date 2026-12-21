# 易通（Yitong）

面向重庆移通学院的校园智能问答助手。把学校官网、招生简章、学院介绍等资料沉淀成可检索的知识库，结合联网搜索回答学生和家长的问题，并给出可追溯的引用来源。

除了聊天，它还带一套完整的管理后台：用户与邀请码、模型供应商、检索模型、MCP 服务、上下文预算、配额、安全事件。

## 功能

| 模块 | 说明 |
| --- | --- |
| 对话 | 流式输出、思考模式开关、联网搜索开关、附件问答、Markdown 渲染、引用来源弹窗 |
| 知识库 | 上传文件或整个文件夹，自动切片并向量化；支持重试、删除、导出、重建索引与进度展示 |
| 检索 | 向量（pgvector）+ 关键词（bigram 全文检索）混合召回，RRF 融合，可选重排服务 |
| 会话 | 置顶、重命名、删除；按标题或**对话正文**搜索；右侧提问导航可快速跳转 |
| 模型 | 多供应商（Ollama / OpenAI 兼容），模型目录管理；管理员可在输入框快速切换 |
| MCP | 接入远程 MCP 服务（当前适配 Tavily），联网搜索优先走 MCP，失败降级到 360 |
| 安全 | 提示词注入检测、越狱指令直接拒绝、系统提示 canary 泄露检测、输出密钥掩码、安全事件记录 |
| 管理 | 用户与邀请码、每日配额、上下文预算、检索参数、管理员操作审计 |

> 新装环境默认**不开启检索**、也**不预置向量模型**：先在管理后台配置好模型，再打开 RAG 开关，才能上传文档。

## 技术栈

- **后端**：Python 3.12、FastAPI、SQLAlchemy 2、Alembic、PostgreSQL 17 + pgvector
- **前端**：React 19、TypeScript、Vite 8
- **模型**：LangChain（Ollama / OpenAI 兼容），对话模型、向量模型与重排模型均可在后台配置
- **部署**：Docker Compose（后端 + 前端 Nginx + 数据库）

## 架构

```
浏览器
  │  /api/*
  ▼
Nginx（前端静态资源 + 反向代理）
  ├── React SPA
  └── FastAPI
        ├── 认证与配额（JWT / 邀请码 / 限流）
        ├── 聊天编排（上下文预算 → 工具调用 → 安全过滤 → 落库）
        ├── 检索（pgvector 向量 + bigram 关键词 + RRF + 重排）
        ├── MCP 客户端（Tavily 等远程工具）
        └── 模型适配（Ollama / OpenAI 兼容）
              │
              ▼
        PostgreSQL 17 + pgvector（业务数据 + 切片 + 向量）
```

上下文按优先级装配：系统提示 → 长期记忆 → 本轮附件 → 检索资料 → 历史消息，每一部分都有独立 token 预算，超出预算时按优先级截断而不是整体丢弃。

## 快速开始

### 前置要求

| 依赖             | 版本                      | 用途                 |
| -------------- | ----------------------- | ------------------ |
| Docker Desktop | 含 Compose v2            | 方式一必需；方式二也需要用它起数据库 |
| 网络             | 可访问 Docker Hub、npm、PyPI | 首次构建要拉基础镜像和依赖      |
| 内存             | 建议 4 GB 以上可用            | 数据库 + 后端 + 浏览器     |
| Python         | 3.12（自带 `uv` 更省事）       | 方式二必需              |
| Node.js        | 22                      | 方式二必需              |

### 方式一：Docker Compose（推荐）

**第 1 步：准备环境变量文件**

在项目根目录打开终端，执行（不要漏掉开头的点）：

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

```bash
# macOS / Linux
cp .env.example .env
```

执行后根目录会多出一个 `.env`，这是本地配置，不会进版本库。

**第 2 步：生成两个密钥并填进 `.env`**

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

执行**两次**，得到两个不同的 64 位字符串，分别填给：

| 变量 | 用途 |
| --- | --- |
| `YITONG_JWT_SECRET` | 登录令牌签名 |
| `YITONG_MODEL_KEY_SECRET` | 加密数据库里的模型 API Key，**更换后已存的 Key 需要重新录入** |

用记事本或编辑器打开 `.env`，把这两行等号后面的值替换掉。生产部署再额外设置 `YITONG_DB_PASSWORD`，它同时用于数据库容器和后端连接串。

**第 3 步：构建并启动**

继续在项目根目录终端执行：

```bash
docker compose up -d --build
```

首次会构建前后端镜像并下载基础镜像，时间取决于网络（通常几分钟）；之后再执行同一条命令就是增量构建。看到类似 `backend Started`、`frontend Started` 即成功。

**第 4 步：确认状态**

```bash
docker compose ps                 # backend 显示 healthy 才可以访问
docker compose logs -f backend     # 卡住时看这里，Ctrl+C 退出日志
```

浏览器打开 <http://localhost:8080>。**第一个注册的账号会自动成为管理员**，之后的新账号需要管理员发邀请码。

**第 5 步：首次配置**

1. 主页面左下角进入「管理员面板 → 模型」：添加一个供应商（Ollama 或 OpenAI 兼容）、一个对话模型，并设为默认。
2. （可选）使用知识库（RAG）：「管理员面板 → 文档管理 → 文档检索设置」：
   - 打开最上方的「RAG 检索」开关。
   - 添加一个**向量模型**并选中（Ollama 的 embedding 模型，或任意 OpenAI 兼容的向量服务）；
   - 换向量模型或切片参数后要点一次「重建索引」；空库首次上传会自动把向量列调整到模型维度，已有切片时更换模型才必须重建；
   - 需要重排服务再添加重排模型（可选）；
3. 回到「文档管理」，上传文件或整个文件夹，上传后自动切片并向量化。

**常用命令**

```bash
docker compose logs -f backend     # 看后端日志
docker compose restart backend     # 只重启后端
docker compose down                # 停止并删除容器，数据卷保留
docker compose down -v             # 连数据卷一起删（谨慎）
```

### 方式二：本地开发

不构建镜像，后端和前端各跑一个热重载服务，适合改代码调试。
先确认工具就位：

```bash
python --version     # 3.12.x
node --version       # v22.x
uv --version         # 没装的话见下面的说明
```

`uv` 没装时（任选其一）：

```powershell
# Windows
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**1、启动数据库：在项目根目录打开终端执行**

```bash
docker compose -f docker-compose.db.yml up -d
docker ps                     # 应看到 yitong-db，状态 Up
```

这一步只启动 PostgreSQL（容器名 `yitong-db`，映射到本机 5432），不含后端和前端。（完成后可关闭该终端）

**2：启动后端（新开一个项目根目录终端执行）**：

```bash
uv sync                                  # 按 uv.lock 创建 .venv 并装依赖
uv run alembic upgrade head              # 建表，首次执行会创建 pgvector 扩展
uv run yitong                            # 启动服务，监听 http://127.0.0.1:8000
```

看到 `Uvicorn running on http://127.0.0.1:8000` 即成功。保持这个终端不要关，另开一个验证：

```bash
curl http://127.0.0.1:8000/health
```

返回 `{"status":"ok"...}` 说明后端与数据库都通了。接口文档在 <http://127.0.0.1:8000/docs>。

**3、启动前端：新开一个项目根目录终端执行**

```bash
cd web
npm install                              # 首次执行，按 package-lock.json 装依赖
npm run dev                              # 启动 Vite，监听 http://localhost:5173
```

浏览器打开 <http://localhost:5173>。前端会把 `/api/*` 转发到 `http://127.0.0.1:8000`（见 [web/vite.config.ts](web/vite.config.ts)），所以前后端分开跑也不会有跨域问题，也不用额外配 CORS。

**本地开发的常见坑**

| 现象 | 原因与处理 |
| --- | --- |
| `ModuleNotFoundError: No module named 'yitong'` | 移动过项目目录导致 `.venv` 里的可编辑安装路径失效，执行 `uv sync --frozen` 重建 |
| 后端启动报连不上数据库 | 终端 1 的 `yitong-db` 没起，或本机 5432 被别的 PostgreSQL 占用 |
| 迁移报缺少 `vector` 扩展 | 数据库用户没有建扩展权限，用超级用户执行 `CREATE EXTENSION vector;` 后重试 |
| 页面能开但接口 404 | 只起了前端没起后端，确认 8000 端口有服务 |
| `npm run dev` 端口被占用 | Vite 会自动换到 5174，看终端输出的实际地址 |

迁移文件已包含 `CREATE EXTENSION IF NOT EXISTS vector`，数据库用户需要有创建扩展的权限。

### 接入模型


- **本地**：安装 [Ollama](https://ollama.com/)，拉取一个对话模型和一个向量模型：

  ```bash
  ollama pull <对话模型>     # 对话
  ollama pull <向量模型>     # 向量，从 Ollama 模型库里挑一个 embedding 模型
  ```

  对话模型通过「管理员面板 → 模型」添加并设为默认，不走环境变量。

- **云端**：供应商选「OpenAI 兼容」，填 Base URL 和 API Key。
- **重排（可选）**：任何兼容 `/v1/rerank` 的服务，本地可用 llama.cpp 启动重排模型。

更细的 Ollama 接入步骤见 [docs/ollama.md](docs/ollama.md)。

## 配置

所有配置走环境变量，前缀 `YITONG_`，也可以写在 `.env` 里。常用项：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `YITONG_DATABASE_URL` | 本地 PostgreSQL | 必须支持 pgvector，不支持 SQLite |
| `YITONG_JWT_SECRET` | 开发默认值 | 生产必换，至少 32 字节 |
| `YITONG_MODEL_KEY_SECRET` | 开发默认值 | 模型 Key 的加密主密钥 |
| `YITONG_ENV` | `dev` | 非 `dev/test/local` 时会强制校验上面两个密钥 |
| `YITONG_OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | 本地 Ollama 地址 |
| `YITONG_OLLAMA_NUM_CTX` | `32768` | 本地上下文窗口；太小会导致 RAG 提示被截断 |
| `YITONG_EMBEDDING_MODEL` | 空 | 向量模型；留空表示由后台配置，不预置 |
| `YITONG_CHUNK_SIZE` | `600` | 切片大小，改后需要重建索引 |
| `YITONG_CHUNK_OVERLAP` | `80` | 相邻切片重叠 |
| `YITONG_RETRIEVAL_TOP_K` | `5` | 返回给模型的资料片段数 |
| `YITONG_RETRIEVAL_MIN_SCORE` | `0.35` | 向量召回的最低相似度 |
| `YITONG_MAX_UPLOAD_MB` | `20` | 单文件上传上限 |
| `YITONG_RATE_LIMIT_PER_MINUTE` | `20` | 普通用户每分钟请求数，管理员不受限 |
| `YITONG_SECURITY_EVENT_RETENTION_DAYS` | `90` | 安全事件保留天数，0 表示永久保留 |
| `YITONG_CORS_ORIGINS` | 空 | 前后端同源留空；跨域时填逗号分隔的来源 |
| `YITONG_TRUST_FORWARDED_FOR` | `false` | 确认经过自己的反向代理后才设为 true |

完整清单见 [.env.example](.env.example) 和 [src/yitong/config.py](src/yitong/config.py)。

## 目录结构

```
.
├── src/yitong/
│   ├── api/                    接口层
│   │   ├── chat.py             聊天路由与请求流程
│   │   ├── chat_prompt.py      上下文装配（系统提示、附件、检索资料、历史预算）
│   │   ├── chat_tools.py       工具协议（原生 tool_calls 与文本 JSON 兜底）
│   │   ├── documents.py        文档上传、导出、软删除、重建索引
│   │   ├── rag_settings.py     检索开关与切片参数
│   │   ├── retrieval_models.py 向量/重排模型的增删改与连通性测试
│   │   ├── sessions.py         会话与来源记录
│   │   ├── attachments.py      附件解析
│   │   ├── auth.py             登录、注册、邀请码
│   │   ├── admin_users.py      用户管理
│   │   ├── admin_models.py     模型供应商与模型目录
│   │   ├── admin_mcp.py        MCP 服务管理
│   │   ├── admin_security.py   安全事件查询
│   │   ├── quotas.py / limits.py  配额与限流
│   │   ├── context_settings.py 上下文预算
│   │   └── settings.py / models.py / agent_settings.py
│   ├── rag/                    检索链路
│   │   ├── splitter.py         切片（默认 600 字 / 80 重叠）
│   │   ├── extract.py          PDF / Word / Markdown / TXT 解析
│   │   ├── embed.py            向量化
│   │   ├── store.py            pgvector 写入与召回
│   │   ├── bm25.py             中文 bigram 关键词检索
│   │   ├── retrieve.py         混合召回与 RRF 融合
│   │   ├── rerank.py           可选重排
│   │   └── reindex.py / pipeline.py
│   ├── security/               提示词防护、密码、令牌、密钥加解密、安全事件
│   ├── provider/               模型供应商适配（Ollama / OpenAI 兼容）
│   ├── agent/                  系统提示与工具定义
│   ├── db/                     ORM 模型、会话、向量类型
│   ├── config.py               环境变量与默认值
│   ├── main.py                 FastAPI 入口
│   ├── mcp_client.py           MCP 客户端
│   ├── evaluation.py           评估指标
│   └── rate_limit.py / audit.py / usage.py / logging_config.py
├── migrations/                 Alembic 迁移（0001 ~ 0017）
├── scripts/
│   ├── evaluate.py             评估集
│   ├── redteam.py              红队题集
│   ├── backup.py               数据库 dump + 上传文件打包
│   ├── search.py               手动测试知识库检索
│   └── web_search.py           手动测试联网搜索
├── tests/                      pytest（临时 SQLite，不依赖外部数据库）
├── web/
│   ├── src/api/                接口封装
│   ├── src/components/         聊天组件与管理面板
│   ├── src/pages/              聊天页、登录页
│   ├── src/types/              TypeScript 类型
│   ├── nginx.conf              容器内静态资源与反向代理
│   └── vite.config.ts          开发代理与分包
├── docs/ollama.md              Ollama 接入说明
├── Dockerfile                  后端镜像
├── docker-compose.yml          一键部署（db + backend + frontend）
├── docker-compose.db.yml       只起数据库，供本地开发
├── alembic.ini / pyproject.toml / uv.lock
└── .github/workflows/ci.yml    持续集成
```

运行时目录（不入库）：`data/uploads` 存原文件，`data/eval/results` 存评估报告，`backups` 存备份。

## 开发与质量

```bash
uv run ruff check src tests     # 静态检查
uv run pytest -q                # 单元测试，不需要外部数据库
cd web && npm run lint && npm run build
```

CI 会在推送和 PR 时跑上述检查（[.github/workflows/ci.yml](.github/workflows/ci.yml)）。

### 运维脚本

```bash
# 评估：先启动后端，用管理员账号（不受额度限制）
#   PowerShell: $env:YITONG_EVAL_EMAIL / $env:YITONG_EVAL_PASSWORD
uv run python scripts/evaluate.py --smoke

# 红队：提示注入与越狱题集，统计命中与误伤
uv run python scripts/redteam.py

# 备份：数据库 dump + 上传文件打包，默认保留最近 7 份
uv run python scripts/backup.py --keep 7

# 调试：直接测检索与联网搜索
uv run python scripts/search.py 下学期什么时候开学
uv run python scripts/web_search.py 重庆移通学院 校训
```

> 评估题库（`data/eval/questions.json`）和红队题集不随项目发布，属于内部测试材料。需要时按 `{id, question, expect_keywords, expect_source}` 的格式自备。

## 常见问题

**上传文档提示「还没有选择向量模型」？**
新环境不预置向量模型。先到「管理员面板 → 文档管理 → 文档检索设置」添加并选择一个向量模型，再打开 RAG 开关。

**为什么检索设置里模型是空的、也没有维度？**
默认不绑定任何模型，维度也只在真正建过索引后才有意义。选好模型并上传文档后，这里会显示实际维度。

**可以选任意向量模型吗？**
可以，维度上限 2000。空库首次上传会自动把向量列调整到该模型的维度；已有切片时更换模型才需要重建索引。

**换了 `YITONG_MODEL_KEY_SECRET` 之后模型报「API Key 解密失败」？**
这个密钥用于加密数据库里的供应商 Key。换密钥后需要到「模型管理」和「MCP 服务」里重新录入 API Key。

**关掉 RAG 后模型回答变差？**
知识库关闭时不会再下发校内检索工具，需要打开输入框旁的「联网」开关，模型才会用内置的 360 检索（或提供网络搜索的MCP）。

**上传的文档在哪里？**
原文件在 `data/uploads`，切片和向量在 PostgreSQL 的 `chunks` 表。

**在文档管理界面里删除文档后，模型还会引用它？**
删除是软删除（只标记 `deleted_at`），切片仍留在库里参与检索。要彻底移除需要重建索引。

**8080 端口被占用怎么办？**
修改 `docker-compose.yml` 里 frontend 的端口映射，例如 `"8081:80"`，然后重新 `docker compose up -d`。

## 许可证

尚未添加 LICENSE 文件。
