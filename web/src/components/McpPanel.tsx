import { useEffect, useState } from 'react'
import { ApiError, api } from '../api/client'
import type { McpServer, McpTool } from '../types'
import './settings.css'

export default function McpPanel() {
  const [servers, setServers] = useState<McpServer[]>([])
  const [tools, setTools] = useState<Record<number, McpTool[]>>({})
  const [expanded, setExpanded] = useState<Record<number, boolean>>({})
  const [editing, setEditing] = useState<McpServer | 'new' | null>(null)
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)

  async function reload() {
    try {
      setServers(await api.listMcpServers())
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '读取 MCP 服务失败')
    }
  }

  useEffect(() => {
    api
      .listMcpServers()
      .then(setServers)
      .catch(() => setError('读取 MCP 服务失败'))
  }, [])

  async function run(action: () => Promise<unknown>, success: string) {
    setBusy(true)
    setError('')
    setMsg('')
    try {
      await action()
      await reload()
      setMsg(success)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '操作失败')
    } finally {
      setBusy(false)
    }
  }

  async function testServer(server: McpServer) {
    setBusy(true)
    setError('')
    setMsg('')
    try {
      const result = await api.testMcpServer(server.id)
      if (result.ok) {
        setMsg(result.message)
        await reload()
      } else {
        setError(result.message || '连接失败')
        await reload()
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '连接失败')
    } finally {
      setBusy(false)
    }
  }

  async function syncServer(server: McpServer) {
    setBusy(true)
    setError('')
    setMsg('')
    try {
      const list = await api.syncMcpServer(server.id)
      setTools((prev) => ({ ...prev, [server.id]: list }))
      setExpanded((prev) => ({ ...prev, [server.id]: true }))
      setMsg(`已同步 ${list.length} 个工具`)
      await reload()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '同步失败')
    } finally {
      setBusy(false)
    }
  }

  async function toggleServer(server: McpServer) {
    setBusy(true)
    setError('')
    setMsg('')
    try {
      await api.updateMcpServer(server.id, { enabled: !server.enabled })
      await reload()
      setMsg(server.enabled ? '已关闭' : '已启用')
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '切换失败')
    } finally {
      setBusy(false)
    }
  }

  async function toggleTools(server: McpServer) {
    const next = !expanded[server.id]
    setExpanded((prev) => ({ ...prev, [server.id]: next }))
    if (next && tools[server.id] === undefined) {
      try {
        const list = await api.listMcpTools(server.id)
        setTools((prev) => ({ ...prev, [server.id]: list }))
      } catch (e) {
        setError(e instanceof ApiError ? e.message : '读取工具失败')
      }
    }
  }

  function remove(server: McpServer) {
    if (!window.confirm(`删除 MCP 服务「${server.name}」？`)) return
    void run(() => api.deleteMcpServer(server.id), '已删除')
  }

  return (
    <div>
      <div className="panel-head">
        <h3 className="panel-title">MCP 服务</h3>
        <div className="panel-actions">
          <button type="button" className="primary-btn" onClick={() => setEditing('new')}>
            添加 MCP
          </button>
        </div>
      </div>

      <p className="panel-hint">
        支持标准 Streamable HTTP MCP。联网搜索优先使用已启用的搜索 MCP，失败或没有结果时降级到 360。
      </p>

      {error && <div className="panel-error">{error}</div>}
      {msg && <p className="panel-ok">{msg}</p>}

      <div className="provider-list">
        {servers.length === 0 && <p className="panel-hint">还没有 MCP 服务。</p>}

        {servers.map((server) => (
          <div className="provider-item added provider-row" key={server.id}>
            <div className="provider-main mcp-main">
              <span className="provider-icon">M</span>
              <span className="provider-label">{server.name}</span>
              <span className="provider-desc">
                {server.base_url} · {server.tool_count} 个工具
              </span>
              <span className={server.last_status === 'ok' ? 'badge' : 'badge subtle'}>
                {server.last_status === 'ok'
                  ? '已连接'
                  : server.last_status === 'error'
                    ? '连接失败'
                    : '未检测'}
              </span>
              <span className={server.enabled ? 'badge' : 'badge subtle'}>
                {server.enabled ? '已启用' : '已关闭'}
              </span>
            </div>
            <div className="mcp-actions">
              <button
                type="button"
                className={server.enabled ? 'switch on' : 'switch'}
                aria-pressed={server.enabled}
                title={server.enabled ? '关闭' : '启用'}
                disabled={busy}
                onClick={() => void toggleServer(server)}
              >
                <span className="knob" />
              </button>
              <button
                type="button"
                className="ghost-btn mini"
                disabled={busy}
                onClick={() => void testServer(server)}
              >
                测试
              </button>
              <button
                type="button"
                className="ghost-btn mini"
                disabled={busy}
                onClick={() => void syncServer(server)}
              >
                同步工具
              </button>
              <button
                type="button"
                className="ghost-btn mini"
                onClick={() => void toggleTools(server)}
              >
                {expanded[server.id] ? '收起' : '展开'}
              </button>
              <button
                type="button"
                className="ghost-btn mini"
                onClick={() => setEditing(server)}
              >
                编辑
              </button>
              <button
                type="button"
                className="provider-delete"
                disabled={busy}
                onClick={() => remove(server)}
              >
                删除
              </button>
            </div>
            {server.last_error && <p className="panel-error mcp-error">{server.last_error}</p>}
            {expanded[server.id] && (
              <div className="mcp-tools">
                {(tools[server.id] ?? []).length === 0 ? (
                  <span className="panel-hint">还没有工具，点击「同步工具」获取。</span>
                ) : (
                  tools[server.id].map((tool) => (
                    <span className="mcp-tool" key={tool.id} title={tool.description ?? ''}>
                      {tool.name}
                    </span>
                  ))
                )}
              </div>
            )}
          </div>
        ))}
      </div>

      {editing && (
        <McpDialog
          server={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null)
            void reload()
          }}
        />
      )}
    </div>
  )
}

/* ---------- 添加 / 编辑 ---------- */

function McpDialog({
  server,
  onClose,
  onSaved,
}: {
  server: McpServer | null
  onClose: () => void
  onSaved: () => void
}) {
  const [name, setName] = useState(server?.name ?? '')
  const [baseUrl, setBaseUrl] = useState(server?.base_url ?? '')
  const [apiKey, setApiKey] = useState('')
  const [enabled, setEnabled] = useState(server?.enabled ?? true)
  const [timeoutSeconds, setTimeoutSeconds] = useState(server?.timeout_seconds ?? 20)
  const [showKey, setShowKey] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)

  async function test() {
    setTesting(true)
    setError('')
    setNotice('')
    try {
      const result = server
        ? await api.testMcpServer(server.id)
        : await api.testMcpDraft({
            base_url: baseUrl.trim(),
            api_key: apiKey.trim(),
            timeout_seconds: timeoutSeconds,
          })
      if (result.ok) {
        setNotice(result.message)
      } else {
        setError(result.message || '连接失败')
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '连接失败')
    } finally {
      setTesting(false)
    }
  }

  async function submit() {
    if (!name.trim()) return setError('名称不能为空')
    if (!baseUrl.trim()) return setError('Base URL 不能为空')

    setSaving(true)
    setError('')
    try {
      if (server) {
        await api.updateMcpServer(server.id, {
          name: name.trim(),
          base_url: baseUrl.trim(),
          api_key: apiKey.trim() || undefined,
          enabled,
          timeout_seconds: timeoutSeconds,
        })
      } else {
        await api.createMcpServer({
          name: name.trim(),
          base_url: baseUrl.trim(),
          api_key: apiKey.trim(),
          enabled,
          timeout_seconds: timeoutSeconds,
        })
      }
      onSaved()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '保存失败')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="dialog-mask">
      <div className="dialog">
        <div className="dialog-head">
          <span>{server ? '编辑 MCP 服务' : '添加 MCP 服务'}</span>
          <button type="button" className="dialog-close" onClick={onClose}>
            ×
          </button>
        </div>

        <div className="dialog-body add-body">
          <div className="dialog-scroll">
            <label className="form-row">
              <span className="form-label">名称</span>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="例如 Tavily、内部知识库"
              />
            </label>

            <label className="form-row">
              <span className="form-label">
                <i className="req">*</i>Base URL
              </span>
              <input
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                placeholder="https://your-mcp-server.example.com/mcp"
              />
              <span className="form-hint">
                标准 Streamable HTTP MCP 地址即可；鉴权默认用
                Authorization: Bearer &lt;API Key&gt;，无鉴权服务可留空。
              </span>
            </label>

            <label className="form-row">
              <span className="form-label">API Key</span>
              <span className="key-wrap">
                <input
                  type={showKey ? 'text' : 'password'}
                  name="yitong-mcp-api-key"
                  autoComplete="new-password"
                  data-lpignore="true"
                  data-1p-ignore="true"
                  spellCheck={false}
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder={
                    server ? '已配置，留空不修改' : '需要鉴权时填，无鉴权可留空'
                  }
                />
                <button
                  type="button"
                  className="eye"
                  title="按住查看"
                  onMouseDown={() => setShowKey(true)}
                  onMouseUp={() => setShowKey(false)}
                  onMouseLeave={() => setShowKey(false)}
                >
                  ◉
                </button>
              </span>
            </label>

            <div className="form-row">
              <span className="form-label">启用</span>
              <div className="row">
                <span>联网搜索优先使用这个 MCP</span>
                <button
                  type="button"
                  className={enabled ? 'switch on' : 'switch'}
                  aria-pressed={enabled}
                  onClick={() => setEnabled((value) => !value)}
                >
                  <span className="knob" />
                </button>
              </div>
            </div>

            <label className="form-row">
              <span className="form-label">超时（秒）</span>
              <input
                type="number"
                min={5}
                max={120}
                value={timeoutSeconds}
                onChange={(e) => setTimeoutSeconds(Number(e.target.value))}
              />
            </label>
          </div>

          <div className="advanced-dock">
            {error && <div className="panel-error">{error}</div>}
            {notice && <p className="panel-ok">{notice}</p>}
          </div>
        </div>

        <div className="dialog-foot">
          <button type="button" className="ghost-btn" disabled={testing} onClick={() => void test()}>
            {testing ? '测试中…' : '测试连接'}
          </button>
          <div className="foot-btns">
            <button type="button" className="ghost-btn" onClick={onClose}>
              取消
            </button>
            <button type="button" className="primary-btn" disabled={saving} onClick={() => void submit()}>
              {saving ? '保存中…' : '保存'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
