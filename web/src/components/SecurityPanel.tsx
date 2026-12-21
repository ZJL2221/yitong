import { useEffect, useState } from 'react'
import { ApiError, api } from '../api/client'
import type { SecurityEvent, SecuritySummary } from '../types'
import './settings.css'

const KIND_LABELS: Record<string, string> = {
  prompt_risk: '风险输入',
  prompt_refused: '直接拒绝',
  prompt_leak_blocked: '泄露拦截',
  login_failed: '登录失败',
  mcp_error: 'MCP 异常',
}

/** 指标卡固定按这个顺序排，避免数据变化时卡片位置跳动 */
const METRICS: { key: string; label: string }[] = [
  { key: 'prompt_risk', label: '风险输入' },
  { key: 'prompt_refused', label: '直接拒绝' },
  { key: 'prompt_leak_blocked', label: '泄露拦截' },
  { key: 'login_failed', label: '登录失败' },
  { key: 'mcp_error', label: 'MCP 异常' },
]

const DETAIL_LABELS: Record<string, string> = {
  stream: '流式',
  length: '长度',
  email: '邮箱',
  ip: 'IP',
  reason: '原因',
  server: 'MCP 服务',
  tool: '工具',
  error: '错误',
}

const REASON_LABELS: Record<string, string> = {
  bad_password: '密码错误',
  disabled: '账号已禁用',
}

const PAGE_SIZE = 20
const AUTO_REFRESH_MS = 30_000

type Filters = { kind: string; user: string; start: string; end: string }

const EMPTY_FILTERS: Filters = { kind: '', user: '', start: '', end: '' }

function dateStart(value: string): string | undefined {
  return value ? new Date(`${value}T00:00:00`).toISOString() : undefined
}

function dateEnd(value: string): string | undefined {
  return value ? new Date(`${value}T23:59:59.999`).toISOString() : undefined
}

function fetchPage(filters: Filters, offset: number) {
  return api.listSecurityEvents({
    kind: filters.kind || undefined,
    user: filters.user.trim() || undefined,
    start: dateStart(filters.start),
    end: dateEnd(filters.end),
    limit: PAGE_SIZE,
    offset,
  })
}

function errorText(e: unknown): string {
  return e instanceof ApiError ? e.message : '读取安全事件失败'
}

function formatDetail(detail: Record<string, unknown>): string {
  const entries = Object.entries(detail)
  if (entries.length === 0) return '无详情'
  return entries
    .map(([key, value]) => {
      const label = DETAIL_LABELS[key] ?? key
      if (typeof value === 'boolean') return `${label}：${value ? '是' : '否'}`
      if (value === null || value === undefined || value === '') {
        return `${label}：—`
      }
      if (typeof value === 'object') return `${label}：${JSON.stringify(value)}`
      const text =
        key === 'reason'
          ? (REASON_LABELS[String(value)] ?? String(value))
          : String(value)
      return `${label}：${text}`
    })
    .join(' · ')
}

export default function SecurityPanel() {
  const [form, setForm] = useState<Filters>(EMPTY_FILTERS)
  const [query, setQuery] = useState<Filters>(EMPTY_FILTERS)
  const [summary, setSummary] = useState<SecuritySummary | null>(null)
  const [events, setEvents] = useState<SecurityEvent[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [autoRefresh, setAutoRefresh] = useState(false)
  const [reloadKey, setReloadKey] = useState(0)

  // 首屏、查询、刷新、自动刷新都从第一页重新拉，统一走这一个 effect
  useEffect(() => {
    let active = true
    async function run() {
      setLoading(true)
      setError('')
      try {
        const [page, nextSummary] = await Promise.all([
          fetchPage(query, 0),
          api.getSecuritySummary(7),
        ])
        if (!active) return
        setEvents(page.items)
        setTotal(page.total)
        setSummary(nextSummary)
      } catch (e) {
        if (active) setError(errorText(e))
      } finally {
        if (active) setLoading(false)
      }
    }
    void run()
    return () => {
      active = false
    }
  }, [query, reloadKey])

  useEffect(() => {
    if (!autoRefresh) return
    const timer = window.setInterval(
      () => setReloadKey((v) => v + 1),
      AUTO_REFRESH_MS,
    )
    return () => window.clearInterval(timer)
  }, [autoRefresh])

  async function loadMore() {
    setLoading(true)
    setError('')
    try {
      const page = await fetchPage(query, events.length)
      setEvents((prev) => [...prev, ...page.items])
      setTotal(page.total)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setLoading(false)
    }
  }

  function submit(e: React.FormEvent) {
    e.preventDefault()
    setQuery({ ...form })
  }

  function reset() {
    setForm(EMPTY_FILTERS)
    setQuery(EMPTY_FILTERS)
  }

  return (
    <div>
      <div className="panel-head">
        <h3 className="panel-title">安全</h3>
        <div className="panel-actions">
          <label className="security-auto">
            <span>自动刷新</span>
            <button
              type="button"
              className={autoRefresh ? 'switch on' : 'switch'}
              role="switch"
              aria-checked={autoRefresh}
              aria-label="每 30 秒自动刷新"
              onClick={() => setAutoRefresh((v) => !v)}
            >
              <span className="knob" />
            </button>
          </label>
          <button
            type="button"
            className="ghost-btn"
            disabled={loading}
            onClick={() => setReloadKey((v) => v + 1)}
          >
            {loading ? '刷新中…' : '刷新'}
          </button>
        </div>
      </div>

      <p className="panel-hint">
        最近 7 天的风险输入、泄露拦截、登录异常和 MCP 调用失败；提示词注入规则命中都会记录在这里。
      </p>

      {error && <div className="panel-error">{error}</div>}

      <div className="security-metrics">
        <div className="security-metric">
          <span>总事件</span>
          <b>{summary?.total ?? 0}</b>
        </div>
        {METRICS.map((item) => (
          <div className="security-metric" key={item.key}>
            <span>{item.label}</span>
            <b>{summary?.by_kind[item.key] ?? 0}</b>
          </div>
        ))}
      </div>

      <form className="security-filters" onSubmit={submit}>
        <select
          value={form.kind}
          onChange={(e) => setForm({ ...form, kind: e.target.value })}
          aria-label="按类型筛选"
        >
          <option value="">全部类型</option>
          {Object.entries(KIND_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <input
          type="search"
          value={form.user}
          onChange={(e) => setForm({ ...form, user: e.target.value })}
          placeholder="用户邮箱"
          aria-label="按用户邮箱筛选"
        />
        <input
          type="date"
          value={form.start}
          onChange={(e) => setForm({ ...form, start: e.target.value })}
          aria-label="开始日期"
        />
        <input
          type="date"
          value={form.end}
          onChange={(e) => setForm({ ...form, end: e.target.value })}
          aria-label="结束日期"
        />
        <button type="submit" className="primary-btn">
          查询
        </button>
        <button type="button" className="ghost-btn" onClick={reset}>
          重置
        </button>
      </form>

      <h4 className="sub-title">事件记录</h4>
      {events.length === 0 ? (
        <p className="panel-hint">{loading ? '正在加载…' : '暂无安全事件。'}</p>
      ) : (
        <div className="security-events">
          {events.map((event) => (
            <div className="security-event" key={event.id}>
              <div className="security-event-head">
                <span className="security-kind">
                  {KIND_LABELS[event.kind] ?? event.kind}
                </span>
                <span>{event.user_email ?? `用户 ${event.user_id ?? '—'}`}</span>
                <span>{new Date(event.created_at).toLocaleString()}</span>
              </div>
              <div className="security-detail">{formatDetail(event.detail)}</div>
            </div>
          ))}
        </div>
      )}

      {events.length < total && (
        <button
          type="button"
          className="ghost-btn"
          disabled={loading}
          onClick={() => void loadMore()}
        >
          {loading ? '加载中…' : `加载更多（已显示 ${events.length} / ${total}）`}
        </button>
      )}
    </div>
  )
}
