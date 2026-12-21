/** 与后端接口一一对应的类型。改后端 schema 时同步改这里。 */

export interface User {
  id: number
  email: string
  role: 'admin' | 'user'
}

export interface Session {
  id: number
  title: string
  is_pinned: boolean
  created_at: string
  updated_at: string
  /** 搜索命中正文时，命中的那一小段话 */
  match?: string | null
}

export interface Source {
  type: 'local' | 'web'
  title: string
  url: string | null
  snippet: string | null
  score: number | null
  /** 命中片段前后各一段原文，方便理解上下文；联网来源没有 */
  before: string | null
  after: string | null
}

export interface MessageAttachment {
  id: number
  filename: string
  size: number
}

export interface Message {
  id: number
  role: 'user' | 'assistant'
  content: string
  sources: Source[]
  /** 已发送附件，属于这条消息的一部分 */
  attachments: MessageAttachment[]
  created_at: string
}

/** 对话附件：只属于某个会话，处理完成后才能被读取 */
export interface Attachment {
  id: number
  /** 为空表示本轮待发送；有值表示已经随某条消息发送，进入历史 */
  message_id: number | null
  filename: string
  size: number
  status: 'pending' | 'processing' | 'done' | 'failed'
  error: string | null
  created_at: string
  /** 解析完成后的估算 token 数，用于提示是否超出单轮预算 */
  tokens: number
}

export interface UserSettings {
  language: 'zh' | 'en'
  theme: 'light' | 'dark' | 'system'
  font_size: number
  web_search: boolean
  model_id: number | null
}

export interface CatalogModel {
  id: number
  provider_id: number
  /** 预设标识：openai / deepseek / qwen / zhipu / kimi / ollama / custom */
  provider: string
  provider_name: string
  base_url: string | null
  api_key_masked: string | null
  model_name: string
  temperature: number | null
  is_default: boolean
  thinking_enabled: boolean
  thinking_effort: 'high' | 'max'
}

export interface AvailableModel {
  id: number
  model_name: string
  provider: string
  provider_name: string
  thinking_enabled: boolean
  thinking_effort: 'high' | 'max'
}

export type RetrievalModelKind = 'embedding' | 'rerank'
export type RetrievalProvider = 'ollama' | 'openai' | 'llamacpp'

export interface RetrievalModel {
  id: number
  kind: RetrievalModelKind
  name: string
  provider: RetrievalProvider
  base_url: string | null
  dim: number | null
  has_key: boolean
  created_at: string
}

export interface RetrievalModelInput {
  kind: RetrievalModelKind
  name: string
  provider: RetrievalProvider
  base_url?: string | null
  api_key?: string | null
  dim?: number | null
}

export interface RetrievalTestResult {
  ok: boolean
  dim: number | null
  message: string
}

export interface RagSettings {
  enabled: boolean
  embedding_model_id: number | null
  embedding_model: string
  embedding_provider: RetrievalProvider
  embedding_base_url: string | null
  embedding_dim: number | null
  rerank_model_id: number | null
  rerank_model: string
  rerank_provider: RetrievalProvider
  rerank_base_url: string | null
  hybrid_search: boolean
  top_k: number
  rerank_top_n: number
  chunk_size: number
  chunk_overlap: number
  index_signature: string | null
  index_dim: number | null
  indexed_at: string | null
  chunk_count: number
  needs_reindex: boolean
  reindex_status: 'idle' | 'running' | 'done' | 'partial' | 'failed'
  reindex_error: string | null
}

export type DocStatus = 'pending' | 'processing' | 'done' | 'failed'

export interface DocItem {
  id: number
  batch_id: string
  filename: string
  rel_path: string
  size: number
  status: DocStatus
  chunk_count: number
  error: string | null
  created_at: string
}

export interface DocBatch {
  batch_id: string
  total: number
  done: number
  failed: number
  processing: number
}

export interface DocListResponse {
  total_done: number
  documents: DocItem[]
  batch: DocBatch | null
}

export interface DocUploadResult {
  created: number
  batch_id: string
  skipped: { name: string; reason: string }[]
}

export interface AgentSettings {
  system_prompt: string
  long_term_memory: string
}

export interface QuotaSettings {
  user_daily_tokens: number
  site_daily_tokens: number
}

/** 今日用量：管理员在「用量」页看到的统计 */
export interface UserUsage {
  user_id: number
  email: string
  tokens: number
}

export interface SiteUsage {
  day: string
  site_tokens: number
  user_count: number
  users: UserUsage[]
}

export interface ContextSettings {
  max_input_tokens: number
  max_context_tokens: number
  max_history_tokens: number
  max_output_tokens: number
  attachment_tokens: number
  retrieval_tokens: number
  long_term_memory_tokens: number
  tool_max_rounds: number
}

export interface MeLimits {
  max_input_tokens: number
  attachment_token_budget: number
}

/* ---------- MCP ---------- */

export interface McpServer {
  id: number
  name: string
  base_url: string
  api_key_masked: string | null
  enabled: boolean
  timeout_seconds: number
  last_status: 'unknown' | 'ok' | 'error' | string
  last_error: string | null
  last_checked_at: string | null
  tool_count: number
}

export interface McpTool {
  id: number
  name: string
  description: string | null
  enabled: boolean
}

export interface McpTestResult {
  ok: boolean
  tools: string[]
  message: string
}

/* ---------- 安全事件 ---------- */

export interface SecurityEvent {
  id: number
  user_id: number | null
  user_email: string | null
  kind: string
  detail: Record<string, unknown>
  created_at: string
}

export interface SecurityEventPage {
  total: number
  items: SecurityEvent[]
}

export interface SecuritySummary {
  days: number
  total: number
  by_kind: Record<string, number>
}

/* ---------- 用户管理 ---------- */

export interface AdminUser {
  id: number
  email: string
  role: 'admin' | 'user'
  is_active: boolean
  created_at: string
  last_login_at: string | null
  today_tokens: number
  session_count: number
}

export interface AdminUserPage {
  total: number
  page: number
  page_size: number
  items: AdminUser[]
}

export interface AdminUserDetail extends AdminUser {
  last_login_ip: string | null
  invite_code: string | null
  tokens_7d: number
  message_count: number
  attachment_count: number
  daily_quota: number
  remaining_tokens: number
}

export type InviteStatus = 'active' | 'exhausted' | 'expired' | 'revoked'

export interface Invite {
  id: number
  code: string
  email: string | null
  max_uses: number
  used_count: number
  expires_at: string | null
  revoked_at: string | null
  created_at: string
  status: InviteStatus
  /** 用这个邀请码注册的账号邮箱 */
  used_by: string[]
}

export interface AuditLog {
  id: number
  actor_email: string | null
  action: string
  target_type: string | null
  target_id: number | null
  detail: Record<string, unknown> | null
  ip: string | null
  created_at: string
}

export interface AuditLogPage {
  total: number
  items: AuditLog[]
}
