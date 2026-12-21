# Ollama 安装、接入与卸载

> 易通 · 检索模型接入

Ollama 同时能提供对话模型和向量模型。本文只讲**向量模型**：怎么装 Ollama、怎么拉一个 embedding 模型、怎么把它接进易通的文档检索。
文中用 `<向量模型>` 表示模型 ID，实际填 `ollama list` 里看到的那个名字即可。

重排模型是可选项，见第 5 节。

## 目录

1. Ollama 是什么
2. 安装
3. 拉取向量模型
4. 在易通里接入
5. 重排怎么办
6. 更新
7. 卸载
8. 常见问题

## 1. Ollama 是什么

Ollama 是一个本地模型运行时，默认在本机 `127.0.0.1:11434` 提供 HTTP 接口。
易通把它当成「向量模型服务」使用：文档切片和用户问题都发给它，拿回向量。

它默认只监听本机，不带鉴权。不要把 `11434` 直接暴露到公网；需要远程访问时请放在反向代理和访问控制后面。

## 2. 安装

### Windows

任选一种：

- 打开 [ollama.com/download](https://ollama.com/download) 下载安装包；
- 或使用 winget：

```powershell
winget install Ollama.Ollama
```

安装后 Ollama 会在托盘运行，新开一个终端验证：

```powershell
ollama --version
```

### macOS

- 从 [ollama.com/download](https://ollama.com/download) 下载 App；
- 或使用 Homebrew：

```bash
brew install ollama
brew services start ollama
```

### Linux

```bash
curl -fsSL https://ollama.com/install.sh | sh
systemctl status ollama
```

安装脚本会创建 `ollama` 系统用户并注册 systemd 服务。没有 systemd 的环境可以手动运行 `ollama serve`。

## 3. 拉取向量模型

从 Ollama 模型库里选一个 embedding 模型拉下来：

```bash
ollama pull <向量模型>
```

确认模型已经在本地，记下输出的模型 ID：

```bash
ollama list
```

直接测试向量接口（Windows PowerShell 建议用 `curl.exe`）：

```powershell
$body = '{"model":"<向量模型>","input":"测试文本"}'
curl.exe http://127.0.0.1:11434/api/embed `
  -H "Content-Type: application/json" -d $body
```

返回里应该有 `embeddings` 数组。数组长度就是该模型的维度，不同模型不同，后续在易通里留空即可自动探测。

## 4. 在易通里接入

1. 进入「管理员面板 → 文档管理 → 文档检索设置」。
2. 在「向量模型」一栏点「＋ 添加模型」。
3. 按下表填写：

| 字段 | 值 |
| --- | --- |
| 模型 ID | `ollama list` 里看到的 embedding 模型名 |
| 供应商 | Ollama |
| Base URL | 可以留空：本机后端默认用 `http://127.0.0.1:11434`，Docker 后端默认用 `http://host.docker.internal:11434`；要指定别的地址再填 |
| API Key | 不填 |
| 向量维度 | 留空自动探测（推荐），或按模型实际维度填写 |

4. 点「测试连接」，成功后保存并选中。
5. 打开「RAG 检索」总开关。**新装环境默认是关闭的**，开关关着时无法上传文档，也不会检索知识库。
6. 换过向量模型或切片参数后需要到「文档管理」里点「重建索引」；空库首次上传会自动把向量列调整到模型维度，已有切片时更换模型才必须重建。

> 向量模型维度不限（上限 2000）。空库首次上传会自动把向量列调整到该模型的维度；已有切片时更换模型才需要重建索引。

> **后端在 Docker 里连不上 Ollama？**
> 本项目的 `docker-compose.yml` 已经给 backend 配了 `host.docker.internal`，Base URL 留空即可。
> 如果是自建部署，需要给后端加 `extra_hosts: ["host.docker.internal:host-gateway"]`，
> 并确认 Ollama 监听在 `0.0.0.0:11434` 或能被容器访问。

## 5. 重排怎么办

Ollama 的 HTTP 接口只提供生成和向量，不提供 rerank 评分。所以「Ollama 重排」实际上不是 Ollama 的能力，而是通过脚本启动一个兼容 `/v1/rerank` 的本地服务。

三种选择：

1. **不使用重排**：只做向量 + 关键词混合检索，最省事，多数场景够用。
2. **云端重排**：接 Jina、Cohere、硅基流动等兼容 `/v1/rerank` 的服务，填地址和 Key。
3. **本地重排**：用 llama.cpp 加载一个重排模型，开启 `--reranking`，监听一个本地端口。易通里添加「llama.cpp」模型，地址填这个端口即可。

本地重排需要额外的 llama.cpp 和 GGUF 文件；如果不想维护，选 1 或 2 更简单。

## 6. 更新

- Windows：重新运行安装包或 `winget upgrade Ollama.Ollama`。
- macOS：App 内更新，或 `brew upgrade ollama`。
- Linux：重新执行安装脚本 `curl -fsSL https://ollama.com/install.sh | sh`。

更新后 `ollama --version` 确认版本，已有模型不会丢。

## 7. 卸载

卸载分两部分：删程序、删模型。只删程序时模型目录会保留，重新安装后还能用；想彻底释放空间需要手动删模型目录。

### Windows

1. 托盘退出 Ollama；
2. 设置 → 应用 → 已安装的应用 → Ollama → 卸载；
3. 删除模型和残留（可选）：

```powershell
Remove-Item -Recurse -Force "$env:USERPROFILE\.ollama"
Remove-Item -Recurse -Force "$env:LOCALAPPDATA\Programs\Ollama"
```

删除 `.ollama` 会一并删掉所有已下载模型，重新使用需要重新 pull。

### macOS

1. 退出 Ollama 菜单栏图标；
2. 把 `/Applications/Ollama.app` 移到废纸篓；
3. 如果是 Homebrew 安装的：

```bash
brew services stop ollama
brew uninstall ollama
```

删除模型目录（可选）：

```bash
rm -rf ~/.ollama
```

### Linux

```bash
sudo systemctl stop ollama
sudo systemctl disable ollama
sudo rm /etc/systemd/system/ollama.service
sudo rm "$(which ollama)"
sudo rm -rf /usr/share/ollama
sudo userdel ollama
sudo groupdel ollama
rm -rf ~/.ollama
```

最后一行会删除当前用户的模型缓存；如果模型在其他用户下，需要分别删除。

## 8. 常见问题

| 现象 | 处理 |
| --- | --- |
| 连接被拒绝 / Connection refused | Ollama 没启动：Windows/macOS 打开 App；Linux 执行 `systemctl start ollama` 或 `ollama serve`。 |
| 模型不存在（model not found） | 执行 `ollama pull <向量模型>`，并确认填的模型 ID 与 `ollama list` 完全一致。 |
| 测试连接返回 404 | Ollama 版本太旧，不支持 `/api/embed`；升级到最新版。 |
| Docker 里的后端连不上 | Base URL 留空使用默认地址；自建部署确认端口映射、防火墙与 `extra_hosts`。 |
| 向量维度与已有索引不符 | 换过向量模型后维度会变，需要到「文档管理」重建索引。 |
| 速度慢 | 确认在使用 GPU；`ollama ps` 可以看到模型和占用，显存不足会退回 CPU。 |

## 安全建议

- 不要直接把 `11434` 暴露到公网；Ollama 默认没有鉴权。
- 远程使用时放在反向代理后，加 TLS 和访问控制，或只允许内网地址。
- 定期检查 `ollama list` 和磁盘占用，不用的模型及时删除。

---

本文随易通一起维护；如果命令与你的 Ollama 版本不一致，以官方文档 [docs.ollama.com](https://docs.ollama.com) 为准。
