/**
 * 后端请求的唯一出口。
 *
 * 三件事：
 * 1. 自动加 /api 前缀（Vite 会转发到 FastAPI）
 * 2. 自动带 Authorization 头
 * 3. 统一把错误变成 ApiError，调用方只处理一种异常
 */

import type {
  AdminUser,
  AdminUserDetail,
  AdminUserPage,
  AgentSettings,
  Attachment,
  AuditLogPage,
  AvailableModel,
  CatalogModel,
  ContextSettings,
  DocItem,
  DocListResponse,
  DocUploadResult,
  Invite,
  MeLimits,
  Message,
  McpServer,
  McpTestResult,
  McpTool,
  QuotaSettings,
  RagSettings,
  RetrievalModel,
  RetrievalModelInput,
  RetrievalModelKind,
  RetrievalTestResult,
  SecurityEventPage,
  SecuritySummary,
  Session,
  SiteUsage,
  Source,
  User,
  UserSettings,
} from '../types'

const TOKEN_KEY = 'yitong_token'

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token)
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY)
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  // 表单数据交给浏览器自己设 Content-Type（含 boundary），其余按 JSON 发
  const isForm = init.body instanceof URLSearchParams || init.body instanceof FormData
  if (init.body && !isForm) {
    headers.set('Content-Type', 'application/json')
  }

  const res = await fetch(`/api${path}`, { ...init, headers })

  if (res.status === 401) {
    clearToken()
  }

  if (!res.ok) {
    let detail = res.statusText
    try {
      const data = await res.json()
      if (typeof data?.detail === 'string') detail = data.detail
    } catch {
      // 响应不是 JSON，保留默认文案
    }
    throw new ApiError(res.status, detail)
  }

  if (res.status === 204) {
    return undefined as T
  }

  return (await res.json()) as T
}

async function download(path: string): Promise<{ blob: Blob; filename: string }> {
  const headers = new Headers()
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  const res = await fetch(`/api${path}`, { headers })
  if (res.status === 401) clearToken()

  if (!res.ok) {
    let detail = res.statusText
    try {
      const data = await res.json()
      if (typeof data?.detail === 'string') detail = data.detail
    } catch {
      // 非 JSON 错误，保留状态文案
    }
    throw new ApiError(res.status, detail)
  }

  const disposition = res.headers.get('Content-Disposition') || ''
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition)
  const plain = /filename="?([^";]+)"?/i.exec(disposition)
  const filename = encoded
    ? decodeURIComponent(encoded[1])
    : plain
      ? plain[1]
      : 'download'
  return { blob: await res.blob(), filename }
}

export const api = {
  /* ---------- 认证 ---------- */

  register(email: string, password: string, inviteCode?: string): Promise<User> {
    return request('/auth/register', {
      method: 'POST',
      body: JSON.stringify({
        email,
        password,
        invite_code: inviteCode?.trim() || null,
      }),
    })
  },

  async login(email: string, password: string): Promise<void> {
    // 后端用的是 OAuth2 密码流，要求表单格式，不是 JSON
    const body = new URLSearchParams({ username: email, password })
    const data = await request<{ access_token: string }>('/auth/login', {
      method: 'POST',
      body,
    })
    setToken(data.access_token)
  },

  me(): Promise<User> {
    return request('/auth/me')
  },

  /** 修改自己的密码：成功后旧密码与其它设备的登录失效，当前设备换新 token */
  async changePassword(currentPassword: string, newPassword: string): Promise<void> {
    const data = await request<{ access_token: string }>('/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
      }),
    })
    setToken(data.access_token)
  },

  /* ---------- 会话 ---------- */

  listSessions(q?: string): Promise<Session[]> {
    const search = q?.trim() ? `?q=${encodeURIComponent(q.trim())}` : ''
    return request(`/sessions${search}`)
  },

  createSession(title = '新会话'): Promise<Session> {
    return request('/sessions', {
      method: 'POST',
      body: JSON.stringify({ title }),
    })
  },

  updateSession(
    id: number,
    patch: { title?: string; is_pinned?: boolean },
  ): Promise<Session> {
    return request(`/sessions/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    })
  },

  deleteSession(id: number): Promise<void> {
    return request(`/sessions/${id}`, { method: 'DELETE' })
  },

  listMessages(sessionId: number): Promise<Message[]> {
    return request(`/sessions/${sessionId}/messages`)
  },

  /** 删除消息：pair 连回答一起删，from 从这条起全部删掉 */
  deleteMessage(
    sessionId: number,
    messageId: number,
    mode: 'pair' | 'from' = 'pair',
  ): Promise<void> {
    return request(`/sessions/${sessionId}/messages/${messageId}?mode=${mode}`, {
      method: 'DELETE',
    })
  },

  /* ---------- 对话附件 ---------- */

  listAttachments(sessionId: number): Promise<Attachment[]> {
    return request(`/sessions/${sessionId}/attachments`)
  },

  uploadAttachment(sessionId: number, file: File): Promise<Attachment> {
    const body = new FormData()
    body.append('file', file)
    return request(`/sessions/${sessionId}/attachments`, { method: 'POST', body })
  },

  deleteAttachment(sessionId: number, attachmentId: number): Promise<void> {
    return request(`/sessions/${sessionId}/attachments/${attachmentId}`, { method: 'DELETE' })
  },

  /* ---------- 聊天 ---------- */

  /**
   * 流式聊天：meta 先给会话与来源，delta 逐段给正文，done 结束。
   * 用 fetch + ReadableStream 而不是 EventSource，因为要带 Authorization 头和 POST body。
   */
  async chatStream(
    message: string,
    sessionId: number | null,
    webSearch: boolean,
    attachmentIds: number[],
    handlers: {
      onMeta?: (meta: {
        session_id: number
        provider: string
        model: string
        sources: Source[]
        attachment_truncated?: boolean
      }) => void
      onDelta?: (text: string) => void
      onError?: (message: string) => void
    } = {},
    signal?: AbortSignal,
  ): Promise<{ session_id: number; failed: boolean }> {
    const headers = new Headers({ 'Content-Type': 'application/json' })
    const token = getToken()
    if (token) headers.set('Authorization', `Bearer ${token}`)

    const res = await fetch('/api/chat/stream', {
      method: 'POST',
      headers,
      signal,
      body: JSON.stringify({
        message,
        session_id: sessionId,
        web_search: webSearch,
        attachment_ids: attachmentIds,
      }),
    })

    if (res.status === 401) clearToken()

    if (!res.ok) {
      let detail = res.statusText
      try {
        const data = await res.json()
        if (typeof data?.detail === 'string') detail = data.detail
      } catch {
        // 响应不是 JSON，保留默认文案
      }
      throw new ApiError(res.status, detail)
    }
    if (!res.body) throw new ApiError(500, '当前浏览器不支持流式响应')

    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let activeSession = sessionId ?? 0
    let failed = false

    while (true) {
      const { value, done } = await reader.read()
      if (done) break

      // 去掉 \r，避免兼容 \r\n 换行导致帧切不开
      buffer += decoder.decode(value, { stream: true }).replace(/\r/g, '')

      let cut = buffer.indexOf('\n\n')
      while (cut >= 0) {
        const frame = buffer.slice(0, cut)
        buffer = buffer.slice(cut + 2)
        cut = buffer.indexOf('\n\n')

        const payload = frame
          .split('\n')
          .filter((line) => line.startsWith('data:'))
          .map((line) => line.slice(5).trim())
          .join('')
        if (!payload) continue

        const event = JSON.parse(payload) as {
          type: string
          text?: string
          message?: string
          session_id?: number
          provider?: string
          model?: string
          sources?: Source[]
          failed?: boolean
          attachment_truncated?: boolean
        }

        if (event.type === 'meta') {
          activeSession = event.session_id ?? activeSession
          handlers.onMeta?.({
            session_id: activeSession,
            provider: event.provider ?? '',
            model: event.model ?? '',
            sources: event.sources ?? [],
            attachment_truncated: event.attachment_truncated,
          })
        } else if (event.type === 'delta') {
          handlers.onDelta?.(event.text ?? '')
        } else if (event.type === 'error') {
          failed = true
          handlers.onError?.(event.message ?? '模型服务暂时不可用')
        } else if (event.type === 'done' && event.failed) {
          failed = true
        }
      }
    }

    return { session_id: activeSession, failed }
  },

  /* ---------- 设置 ---------- */

  getSettings(): Promise<UserSettings> {
    return request('/me/settings')
  },

  updateSettings(patch: Partial<UserSettings>): Promise<UserSettings> {
    return request('/me/settings', {
      method: 'PUT',
      body: JSON.stringify(patch),
    })
  },

  getLimits(): Promise<MeLimits> {
    return request('/me/limits')
  },

  /* ---------- 管理员 ---------- */

  listCatalog(): Promise<CatalogModel[]> {
    return request('/admin/models')
  },

  syncOllama(): Promise<CatalogModel[]> {
    return request('/admin/models/sync-ollama', { method: 'POST' })
  },

  createCatalogModel(payload: {
    /** 已有供应商：只传 id，密钥沿用 */
    provider_id?: number | null
    /** 新供应商：预设标识 + 端点 + 密钥 */
    provider: string
    model_name: string
    base_url?: string | null
    api_key?: string | null
    temperature?: number | null
    thinking_enabled?: boolean
    thinking_effort?: 'high' | 'max'
  }): Promise<CatalogModel> {
    return request('/admin/models', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  discoverModels(payload: {
    provider?: string
    provider_id?: number | null
    base_url?: string | null
    api_key?: string | null
  }): Promise<{ models: string[]; count: number }> {
    return request('/admin/models/discover', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  updateCatalogModel(
    id: number,
    payload: {
      model_name?: string
      temperature?: number | null
      is_default?: boolean
      thinking_enabled?: boolean
      thinking_effort?: 'high' | 'max'
    },
  ): Promise<CatalogModel> {
    return request(`/admin/models/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
  },

  listOllamaModels(): Promise<{ provider: string; models: string[]; base_url: string | null }> {
    return request('/models')
  },

  /** 聊天框的模型切换列表（登录可用，不含密钥） */
  listAvailableModels(): Promise<{ models: AvailableModel[]; current_id: number | null }> {
    return request('/models/available')
  },

  testCatalogModel(payload: {
    provider?: string
    provider_id?: number | null
    model_name: string
    base_url?: string | null
    api_key?: string | null
  }): Promise<{ status: string; message: string }> {
    return request('/admin/models/test', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  deleteCatalogModel(id: number): Promise<void> {
    return request(`/admin/models/${id}`, { method: 'DELETE' })
  },

  deleteProvider(providerId: number): Promise<void> {
    return request(`/admin/models/providers/${providerId}`, { method: 'DELETE' })
  },

  getRagSettings(): Promise<RagSettings> {
    return request('/admin/rag-settings')
  },

  updateRagSettings(patch: Partial<RagSettings>): Promise<RagSettings> {
    return request('/admin/rag-settings', {
      method: 'PUT',
      body: JSON.stringify(patch),
    })
  },

  listRetrievalModels(kind: RetrievalModelKind): Promise<RetrievalModel[]> {
    return request(`/admin/retrieval-models?kind=${kind}`)
  },

  createRetrievalModel(payload: RetrievalModelInput): Promise<RetrievalModel> {
    return request('/admin/retrieval-models', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  updateRetrievalModel(id: number, payload: RetrievalModelInput): Promise<RetrievalModel> {
    return request(`/admin/retrieval-models/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    })
  },

  testRetrievalModel(payload: RetrievalModelInput): Promise<RetrievalTestResult> {
    return request('/admin/retrieval-models/test', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  deleteRetrievalModel(id: number): Promise<void> {
    return request(`/admin/retrieval-models/${id}`, { method: 'DELETE' })
  },

  /* ---------- 文档管理 ---------- */

  listDocuments(): Promise<DocListResponse> {
    return request('/admin/documents')
  },

  uploadDocuments(files: File[], paths: string[]): Promise<DocUploadResult> {
    const body = new FormData()
    for (const file of files) body.append('files', file)
    // 路径用 JSON 字符串传，避免浏览器对重复表单字段的处理差异
    body.append('paths', JSON.stringify(paths))
    return request('/admin/documents', { method: 'POST', body })
  },

  retryDocument(id: number): Promise<DocItem> {
    return request(`/admin/documents/${id}/retry`, { method: 'POST' })
  },

  reindexDocuments(): Promise<{ status: string }> {
    return request('/admin/documents/reindex', { method: 'POST' })
  },

  exportDocument(id: number): Promise<{ blob: Blob; filename: string }> {
    return download(`/admin/documents/${id}/export`)
  },

  exportFolder(path: string): Promise<{ blob: Blob; filename: string }> {
    return download(`/admin/documents/export?path=${encodeURIComponent(path)}`)
  },

  deleteDocument(id: number): Promise<void> {
    return request(`/admin/documents/${id}`, { method: 'DELETE' })
  },

  deleteFolder(path: string): Promise<{ deleted: number }> {
    return request('/admin/documents/delete-folder', {
      method: 'POST',
      body: JSON.stringify({ path }),
    })
  },

  /* ---------- 个性化 ---------- */

  getAgentSettings(): Promise<AgentSettings> {
    return request('/admin/agent-settings')
  },

  updateAgentSettings(patch: Partial<AgentSettings>): Promise<AgentSettings> {
    return request('/admin/agent-settings', {
      method: 'PUT',
      body: JSON.stringify(patch),
    })
  },

  /* ---------- 配额 ---------- */

  getQuotas(): Promise<QuotaSettings> {
    return request('/admin/quotas')
  },

  updateQuotas(patch: Partial<QuotaSettings>): Promise<QuotaSettings> {
    return request('/admin/quotas', {
      method: 'PUT',
      body: JSON.stringify(patch),
    })
  },

  getUsage(): Promise<SiteUsage> {
    return request('/admin/quotas/usage')
  },

  /* ---------- 上下文管理 ---------- */

  getContextSettings(): Promise<ContextSettings> {
    return request('/admin/context-settings')
  },

  updateContextSettings(patch: Partial<ContextSettings>): Promise<ContextSettings> {
    return request('/admin/context-settings', {
      method: 'PUT',
      body: JSON.stringify(patch),
    })
  },

  /* ---------- MCP ---------- */

  listMcpServers(): Promise<McpServer[]> {
    return request('/admin/mcp-servers')
  },

  createMcpServer(payload: {
    name: string
    base_url: string
    api_key: string
    enabled: boolean
    timeout_seconds: number
  }): Promise<McpServer> {
    return request('/admin/mcp-servers', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  updateMcpServer(
    id: number,
    payload: {
      name?: string
      base_url?: string
      api_key?: string
      enabled?: boolean
      timeout_seconds?: number
    },
  ): Promise<McpServer> {
    return request(`/admin/mcp-servers/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    })
  },

  deleteMcpServer(id: number): Promise<void> {
    return request(`/admin/mcp-servers/${id}`, { method: 'DELETE' })
  },

  testMcpServer(id: number): Promise<McpTestResult> {
    return request(`/admin/mcp-servers/${id}/test`, { method: 'POST' })
  },

  testMcpDraft(payload: {
    base_url: string
    api_key: string
    timeout_seconds: number
  }): Promise<McpTestResult> {
    return request('/admin/mcp-servers/test', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  syncMcpServer(id: number): Promise<McpTool[]> {
    return request(`/admin/mcp-servers/${id}/sync`, { method: 'POST' })
  },

  listMcpTools(id: number): Promise<McpTool[]> {
    return request(`/admin/mcp-servers/${id}/tools`)
  },

  /* ---------- 安全事件 ---------- */

  listSecurityEvents(params: {
    kind?: string
    user?: string
    start?: string
    end?: string
    limit?: number
    offset?: number
  } = {}): Promise<SecurityEventPage> {
    const search = new URLSearchParams()
    if (params.kind) search.set('kind', params.kind)
    if (params.user) search.set('user', params.user)
    if (params.start) search.set('start', params.start)
    if (params.end) search.set('end', params.end)
    search.set('limit', String(params.limit ?? 20))
    search.set('offset', String(params.offset ?? 0))
    return request(`/admin/security-events?${search.toString()}`)
  },

  getSecuritySummary(days = 7): Promise<SecuritySummary> {
    return request(`/admin/security-events/summary?days=${days}`)
  },

  /* ---------- 用户管理 ---------- */

  listUsers(params: {
    q?: string
    role?: string
    status?: string
    activity?: string
    page?: number
    page_size?: number
  } = {}): Promise<AdminUserPage> {
    const search = new URLSearchParams()
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null && value !== '') {
        search.set(key, String(value))
      }
    }
    return request(`/admin/users?${search.toString()}`)
  },

  getUser(id: number): Promise<AdminUserDetail> {
    return request(`/admin/users/${id}`)
  },

  updateUser(
    id: number,
    patch: { is_active?: boolean; role?: 'user' | 'admin' },
  ): Promise<AdminUser> {
    return request(`/admin/users/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    })
  },

  resetUserPassword(id: number): Promise<{ temporary_password: string }> {
    return request(`/admin/users/${id}/reset-password`, { method: 'POST' })
  },

  logoutAllUser(id: number): Promise<void> {
    return request(`/admin/users/${id}/logout-all`, { method: 'POST' })
  },

  deleteUser(id: number): Promise<void> {
    return request(`/admin/users/${id}`, { method: 'DELETE' })
  },

  listInvites(): Promise<Invite[]> {
    return request('/admin/invites')
  },

  createInvite(payload: {
    email?: string | null
    max_uses?: number
    expires_in_days?: number | null
  }): Promise<Invite> {
    return request('/admin/invites', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  revokeInvite(id: number): Promise<void> {
    return request(`/admin/invites/${id}`, { method: 'DELETE' })
  },

  listAuditLogs(
    params: {
      action?: string
      actor?: string
      start?: string
      end?: string
      limit?: number
      offset?: number
    } = {},
  ): Promise<AuditLogPage> {
    const search = new URLSearchParams()
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null && value !== '') {
        search.set(key, String(value))
      }
    }
    return request(`/admin/audit-logs?${search.toString()}`)
  },
}
