import { useEffect, useState, type FormEvent } from 'react'
import { ApiError, api } from '../api/client'
import type { AdminUser, AdminUserDetail, AuditLog, Invite } from '../types'

type Tab = 'users' | 'invites' | 'audit'

const PAGE_SIZE = 20
const LOG_PAGE_SIZE = 50

const ACTION_LABELS: Record<string, string> = {
  'user.enable': '启用用户',
  'user.disable': '禁用用户',
  'user.role': '调整角色',
  'user.logout_all': '强制下线',
  'user.reset_password': '重置密码',
  'user.delete': '删除用户',
  'invite.create': '创建邀请码',
  'invite.revoke': '作废邀请码',
  'model.create': '添加模型',
  'model.update': '修改模型',
  'model.delete': '删除模型',
  'provider.delete': '删除供应商',
  'document.upload': '上传文档',
  'document.retry': '重试文档',
  'rag.update': '修改检索配置',
  'context.update': '修改上下文配置',
  'agent.update': '修改个性化配置',
  'quota.update': '修改配额',
}

const INVITE_LABELS: Record<Invite['status'], string> = {
  active: '可用',
  exhausted: '已用完',
  expired: '已过期',
  revoked: '已作废',
}

const INVITE_TAGS: Record<Invite['status'], string> = {
  active: 'tag ok',
  exhausted: 'tag warn',
  expired: 'tag warn',
  revoked: 'tag off',
}

interface UserFilters {
  q: string
  role: string
  status: string
  activity: string
}

interface AuditFilters {
  action: string
  actor: string
  start: string
  end: string
}

/** 后端时间是带时区的 ISO 字符串，浏览器直接转本地时间。 */
function fmtTime(value: string | null): string {
  if (!value) return '—'
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}

function fmtNumber(value: number): string {
  if (value >= 10000) return `${(value / 10000).toFixed(1)} 万`
  return String(value)
}

function errorText(err: unknown): string {
  return err instanceof ApiError ? err.message : '操作失败，请稍后再试'
}

function detailText(detail: Record<string, unknown> | null): string {
  if (!detail) return '—'
  return Object.entries(detail)
    .map(([key, value]) => `${key}=${Array.isArray(value) ? value.join('/') : String(value)}`)
    .join('，')
}

/** 日期选择器只给日期，后端要完整 ISO 时间；按本地时区补上起止时刻。 */
function auditQueryParams(filters: AuditFilters) {
  return {
    action: filters.action || undefined,
    actor: filters.actor.trim() || undefined,
    start: filters.start ? new Date(`${filters.start}T00:00:00`).toISOString() : undefined,
    end: filters.end ? new Date(`${filters.end}T23:59:59.999`).toISOString() : undefined,
  }
}

/** 用户管理：账号、邀请码、审计日志三个子页签。 */
export default function UsersPanel() {
  const [tab, setTab] = useState<Tab>('users')

  /* 账号列表 */
  const [users, setUsers] = useState<AdminUser[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [filters, setFilters] = useState<UserFilters>({
    q: '',
    role: '',
    status: '',
    activity: '',
  })
  const [qInput, setQInput] = useState('')
  const [meId, setMeId] = useState<number | null>(null)
  const [loading, setLoading] = useState(false)
  const [reload, setReload] = useState(0)
  const [userMsg, setUserMsg] = useState('')
  const [temp, setTemp] = useState<{ email: string; password: string } | null>(null)

  /* 账号详情 */
  const [detailId, setDetailId] = useState<number | null>(null)
  const [detail, setDetail] = useState<AdminUserDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)

  /* 邀请码 */
  const [invites, setInvites] = useState<Invite[]>([])
  const [inviteEmail, setInviteEmail] = useState('')
  const [inviteUses, setInviteUses] = useState('1')
  const [inviteDays, setInviteDays] = useState('')
  const [inviteMsg, setInviteMsg] = useState('')
  const [created, setCreated] = useState<Invite | null>(null)
  const [confirmInviteId, setConfirmInviteId] = useState<number | null>(null)
  const [inviteReload, setInviteReload] = useState(0)

  /* 审计 */
  const [auditForm, setAuditForm] = useState<AuditFilters>({
    action: '',
    actor: '',
    start: '',
    end: '',
  })
  const [auditQuery, setAuditQuery] = useState<AuditFilters>({
    action: '',
    actor: '',
    start: '',
    end: '',
  })
  const [logs, setLogs] = useState<AuditLog[]>([])
  const [logTotal, setLogTotal] = useState(0)
  const [logMsg, setLogMsg] = useState('')
  const [logLoading, setLogLoading] = useState(false)
  const [auditReload, setAuditReload] = useState(0)

  useEffect(() => {
    let active = true
    api
      .me()
      .then((me) => {
        if (active) setMeId(me.id)
      })
      .catch(() => {
        // 未登录会被统一拦截，这里不额外处理
      })
    return () => {
      active = false
    }
  }, [])

  /* 账号列表：筛选、分页、操作后刷新都走这里 */
  useEffect(() => {
    let active = true
    async function load() {
      setLoading(true)
      setUserMsg('')
      try {
        const data = await api.listUsers({
          q: filters.q || undefined,
          role: filters.role || undefined,
          status: filters.status || undefined,
          activity: filters.activity || undefined,
          page,
          page_size: PAGE_SIZE,
        })
        if (!active) return
        setUsers(data.items)
        setTotal(data.total)
        // 删掉当前页最后一条后自动回退一页
        if (data.items.length === 0 && page > 1 && data.total > 0) {
          setPage(page - 1)
        }
      } catch (err) {
        if (active) setUserMsg(errorText(err))
      } finally {
        if (active) setLoading(false)
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [filters, page, reload])

  /* 账号详情 */
  useEffect(() => {
    if (detailId === null) return
    let active = true
    async function load() {
      setDetailLoading(true)
      setUserMsg('')
      try {
        const data = await api.getUser(detailId as number)
        if (active) setDetail(data)
      } catch (err) {
        if (active) setUserMsg(errorText(err))
      } finally {
        if (active) setDetailLoading(false)
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [detailId, reload])

  /* 邀请码 */
  useEffect(() => {
    if (tab !== 'invites') return
    let active = true
    async function load() {
      try {
        const list = await api.listInvites()
        if (active) setInvites(list)
      } catch (err) {
        if (active) setInviteMsg(errorText(err))
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [tab, inviteReload])

  /* 审计日志：进入页签或点查询时从第一页加载 */
  useEffect(() => {
    if (tab !== 'audit') return
    let active = true
    async function load() {
      setLogLoading(true)
      setLogMsg('')
      try {
        const data = await api.listAuditLogs({
          ...auditQueryParams(auditQuery),
          limit: LOG_PAGE_SIZE,
          offset: 0,
        })
        if (!active) return
        setLogs(data.items)
        setLogTotal(data.total)
      } catch (err) {
        if (active) setLogMsg(errorText(err))
      } finally {
        if (active) setLogLoading(false)
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [tab, auditQuery, auditReload])

  function changeFilter(key: keyof UserFilters, value: string) {
    setPage(1)
    setFilters((prev) => ({ ...prev, [key]: value }))
  }

  function submitSearch(e: FormEvent) {
    e.preventDefault()
    setPage(1)
    setFilters((prev) => ({ ...prev, q: qInput.trim() }))
  }

  async function toggleActive(user: { id: number; is_active: boolean; email: string }) {
    setUserMsg('')
    try {
      const next = await api.updateUser(user.id, { is_active: !user.is_active })
      setUserMsg(
        next.is_active
          ? `已启用 ${next.email}`
          : `已禁用 ${next.email}，该账号的登录已全部失效`,
      )
      setReload((value) => value + 1)
    } catch (err) {
      setUserMsg(errorText(err))
    }
  }

  async function changeRole(role: 'user' | 'admin') {
    if (!detail) return
    setUserMsg('')
    try {
      await api.updateUser(detail.id, { role })
      setUserMsg(role === 'admin' ? '已设为管理员' : '已设为用户')
      setReload((value) => value + 1)
    } catch (err) {
      setUserMsg(errorText(err))
    }
  }

  async function resetPassword(user: { id: number; email: string }) {
    setUserMsg('')
    try {
      const result = await api.resetUserPassword(user.id)
      setTemp({ email: user.email, password: result.temporary_password })
    } catch (err) {
      setUserMsg(errorText(err))
    }
  }

  async function logoutAll(user: { id: number; email: string }) {
    setUserMsg('')
    try {
      await api.logoutAllUser(user.id)
      setUserMsg(`已让 ${user.email} 在所有设备退出登录`)
    } catch (err) {
      setUserMsg(errorText(err))
    }
  }

  async function removeUser(user: { id: number; email: string }) {
    setUserMsg('')
    try {
      await api.deleteUser(user.id)
      setDetailId(null)
      setDetail(null)
      setConfirmDelete(false)
      setReload((value) => value + 1)
      setUserMsg(`已删除 ${user.email}`)
    } catch (err) {
      setUserMsg(errorText(err))
    }
  }

  function openDetail(id: number) {
    setConfirmDelete(false)
    setUserMsg('')
    setDetailId(id)
  }

  function closeDetail() {
    setDetailId(null)
    setDetail(null)
    setConfirmDelete(false)
  }

  async function copyText(text: string, done: (message: string) => void) {
    try {
      await navigator.clipboard.writeText(text)
      done('已复制到剪贴板')
    } catch {
      done('复制失败，请手动选中复制')
    }
  }

  async function createInvite(e: FormEvent) {
    e.preventDefault()
    setInviteMsg('')
    setCreated(null)

    const uses = Number(inviteUses)
    const days = inviteDays ? Number(inviteDays) : null
    if (!Number.isInteger(uses) || uses < 1 || uses > 100) {
      setInviteMsg('可用次数请填 1 到 100 的整数')
      return
    }
    if (days !== null && (!Number.isInteger(days) || days < 1 || days > 365)) {
      setInviteMsg('有效期请填 1 到 365 天，留空表示长期有效')
      return
    }

    try {
      const invite = await api.createInvite({
        email: inviteEmail.trim() || null,
        max_uses: uses,
        expires_in_days: days,
      })
      setCreated(invite)
      setInviteMsg('邀请码已生成')
      setInviteReload((value) => value + 1)
    } catch (err) {
      setInviteMsg(errorText(err))
    }
  }

  async function revokeInvite(invite: Invite) {
    setInviteMsg('')
    try {
      await api.revokeInvite(invite.id)
      setInviteReload((value) => value + 1)
      setInviteMsg(`已作废 ${invite.code}`)
    } catch (err) {
      setInviteMsg(errorText(err))
    } finally {
      setConfirmInviteId(null)
    }
  }

  function submitAudit(e: FormEvent) {
    e.preventDefault()
    setAuditQuery({ ...auditForm })
  }

  function resetAudit() {
    const empty = { action: '', actor: '', start: '', end: '' }
    setAuditForm(empty)
    setAuditQuery(empty)
  }

  async function loadMoreLogs() {
    setLogLoading(true)
    try {
      const data = await api.listAuditLogs({
        ...auditQueryParams(auditQuery),
        limit: LOG_PAGE_SIZE,
        offset: logs.length,
      })
      setLogs((list) => [...list, ...data.items])
      setLogTotal(data.total)
    } catch (err) {
      setLogMsg(errorText(err))
    } finally {
      setLogLoading(false)
    }
  }

  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const isSelf = detail !== null && detail.id === meId

  const detailCards = detail
    ? [
        { label: '角色', value: detail.role === 'admin' ? '管理员' : '用户' },
        { label: '状态', value: detail.is_active ? '已启用' : '已禁用' },
        { label: '注册时间', value: fmtTime(detail.created_at) },
        { label: '最近登录', value: fmtTime(detail.last_login_at) },
        { label: '最近登录 IP', value: detail.last_login_ip ?? '—' },
        { label: '邀请码', value: detail.invite_code ?? '—' },
        {
          label: '今日 token',
          value: `${fmtNumber(detail.today_tokens)} / ${fmtNumber(detail.daily_quota)}`,
        },
        { label: '近 7 天 token', value: fmtNumber(detail.tokens_7d) },
        {
          label: '剩余额度',
          value: detail.role === 'admin' ? '管理员不受限' : fmtNumber(detail.remaining_tokens),
        },
        { label: '会话数', value: String(detail.session_count) },
        { label: '消息数', value: String(detail.message_count) },
        { label: '附件数', value: String(detail.attachment_count) },
      ]
    : []

  return (
    <div>
      {(tab === 'users' || tab === 'audit') && (
        <div className="panel-head actions-only">
          {tab === 'users' && (
            <button
              type="button"
              className="ghost-btn"
              disabled={loading}
              onClick={() => setReload((value) => value + 1)}
            >
              {loading ? '刷新中…' : '刷新'}
            </button>
          )}
          {tab === 'audit' && (
            <button
              type="button"
              className="ghost-btn"
              disabled={logLoading}
              onClick={() => setAuditReload((value) => value + 1)}
            >
              {logLoading ? '刷新中…' : '刷新'}
            </button>
          )}
        </div>
      )}

      <div className="seg panel-subtabs">
        <button
          type="button"
          className={tab === 'users' ? 'on' : ''}
          onClick={() => setTab('users')}
        >
          用户
        </button>
        <button
          type="button"
          className={tab === 'invites' ? 'on' : ''}
          onClick={() => setTab('invites')}
        >
          邀请码
        </button>
        <button type="button" className={tab === 'audit' ? 'on' : ''} onClick={() => setTab('audit')}>
          审计日志
        </button>
      </div>

      {temp && (
        <div className="temp-box">
          <div className="temp-info">
            <b>临时密码（{temp.email}）</b>
            <span>只显示这一次；旧密码与旧登录已立即失效。</span>
          </div>
          <code className="temp-code">{temp.password}</code>
          <button
            type="button"
            className="ghost-btn mini"
            onClick={() => copyText(temp.password, setUserMsg)}
          >
            复制
          </button>
        </div>
      )}

      {tab === 'users' && detailId === null && (
        <>
          <form className="user-filters" onSubmit={submitSearch}>
            <input
              type="search"
              value={qInput}
              onChange={(e) => setQInput(e.target.value)}
              placeholder="搜索邮箱"
              aria-label="搜索邮箱"
            />
            <select
              value={filters.role}
              onChange={(e) => changeFilter('role', e.target.value)}
              aria-label="按角色筛选"
            >
              <option value="">全部角色</option>
              <option value="admin">管理员</option>
              <option value="user">用户</option>
            </select>
            <select
              value={filters.status}
              onChange={(e) => changeFilter('status', e.target.value)}
              aria-label="按状态筛选"
            >
              <option value="">全部状态</option>
              <option value="active">已启用</option>
              <option value="inactive">已禁用</option>
            </select>
            <select
              value={filters.activity}
              onChange={(e) => changeFilter('activity', e.target.value)}
              aria-label="按活跃度筛选"
            >
              <option value="">全部活跃度</option>
              <option value="never">从未登录</option>
              <option value="stale7">7 天未登录</option>
            </select>
            <button type="submit" className="primary-btn">
              搜索
            </button>
          </form>

          {userMsg && <p className="panel-hint">{userMsg}</p>}

          {users.length === 0 ? (
            <p className="panel-hint">{loading ? '正在加载…' : '没有符合条件的账号。'}</p>
          ) : (
            <table className="admin-table">
              <thead>
                <tr>
                  <th>账号</th>
                  <th>角色</th>
                  <th>状态</th>
                  <th>今日 token</th>
                  <th>会话</th>
                  <th>最近登录</th>
                  <th className="actions">操作</th>
                </tr>
              </thead>
              <tbody>
                {users.map((user) => (
                  <tr key={user.id}>
                    <td>
                      <b>{user.email}</b>
                      {user.id === meId && <span className="tag">我</span>}
                    </td>
                    <td>{user.role === 'admin' ? '管理员' : '用户'}</td>
                    <td>
                      <span className={user.is_active ? 'tag ok' : 'tag off'}>
                        {user.is_active ? '已启用' : '已禁用'}
                      </span>
                    </td>
                    <td>{fmtNumber(user.today_tokens)}</td>
                    <td>{user.session_count}</td>
                    <td>{fmtTime(user.last_login_at)}</td>
                    <td className="actions">
                      <div className="row-actions">
                        <button type="button" className="link-btn" onClick={() => openDetail(user.id)}>
                          详情
                        </button>
                        <button
                          type="button"
                          className="link-btn"
                          disabled={user.id === meId}
                          onClick={() => toggleActive(user)}
                        >
                          {user.is_active ? '禁用' : '启用'}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          <div className="pager">
            <button
              type="button"
              className="ghost-btn mini"
              disabled={page <= 1 || loading}
              onClick={() => setPage((value) => Math.max(1, value - 1))}
            >
              上一页
            </button>
            <span>
              第 {page} / {pages} 页 · 共 {total} 个账号
            </span>
            <button
              type="button"
              className="ghost-btn mini"
              disabled={page >= pages || loading}
              onClick={() => setPage((value) => value + 1)}
            >
              下一页
            </button>
          </div>

          <p className="panel-hint">
            今日 token 按北京时间统计；会话数是该账号创建过的全部会话。点击「详情」查看用量、邀请码与登录 IP，并进行禁用、重置密码、调整角色或删除。
          </p>
        </>
      )}

      {tab === 'users' && detailId !== null && (
        <>
          <div className="detail-head">
            <button type="button" className="ghost-btn mini" onClick={closeDetail}>
              ← 返回列表
            </button>
            {detail && (
              <span className={detail.is_active ? 'tag ok' : 'tag off'}>
                {detail.is_active ? '已启用' : '已禁用'}
              </span>
            )}
          </div>

          {userMsg && <p className="panel-hint">{userMsg}</p>}

          {detailLoading || !detail ? (
            <p className="panel-hint">正在加载…</p>
          ) : (
            <>
              <h4 className="sub-title">
                {detail.email}
                {isSelf && <span className="tag">我</span>}
              </h4>

              <div className="detail-grid">
                {detailCards.map((card) => (
                  <div className="detail-card" key={card.label}>
                    <span>{card.label}</span>
                    <b>{card.value}</b>
                  </div>
                ))}
              </div>

              <h4 className="sub-title">管理操作</h4>
              <div className="detail-actions">
                <button
                  type="button"
                  className="ghost-btn"
                  disabled={isSelf}
                  onClick={() => toggleActive(detail)}
                >
                  {detail.is_active ? '禁用账号' : '启用账号'}
                </button>
                <button
                  type="button"
                  className="ghost-btn"
                  disabled={isSelf}
                  onClick={() => changeRole(detail.role === 'admin' ? 'user' : 'admin')}
                >
                  {detail.role === 'admin' ? '设为用户' : '设为管理员'}
                </button>
                <button
                  type="button"
                  className="ghost-btn"
                  disabled={isSelf}
                  onClick={() => logoutAll(detail)}
                >
                  退出所有设备
                </button>
                <button
                  type="button"
                  className="ghost-btn"
                  disabled={isSelf}
                  onClick={() => resetPassword(detail)}
                >
                  重置密码
                </button>
              </div>

              {isSelf ? (
                <p className="panel-hint">
                  这是当前登录的管理员账号：自己的密码请到「设置 → 账号」修改，不能在这里禁用、降级或删除。
                </p>
              ) : confirmDelete ? (
                <div className="delete-confirm">
                  <p>
                    该账号有 {detail.session_count} 个会话、{detail.message_count} 条消息、
                    {detail.attachment_count} 个附件，删除后不可恢复。
                  </p>
                  <div className="row-actions">
                    <button
                      type="button"
                      className="danger-btn"
                      onClick={() => removeUser(detail)}
                    >
                      确认删除
                    </button>
                    <button
                      type="button"
                      className="ghost-btn"
                      onClick={() => setConfirmDelete(false)}
                    >
                      取消
                    </button>
                  </div>
                </div>
              ) : (
                <button
                  type="button"
                  className="danger-btn"
                  onClick={() => setConfirmDelete(true)}
                >
                  删除账号
                </button>
              )}

              <p className="panel-hint">
                「退出所有设备」只让旧登录失效，不禁用账号也不改密码；禁用会同时阻止再次登录。
              </p>
            </>
          )}
        </>
      )}

      {tab === 'invites' && (
        <>
          {created && (
            <div className="temp-box">
              <div className="temp-info">
                <b>新邀请码</b>
                <span>
                  可用 {created.max_uses} 次
                  {created.email ? `，仅限 ${created.email}` : '，不限邮箱'}
                </span>
              </div>
              <code className="temp-code">{created.code}</code>
              <button
                type="button"
                className="ghost-btn mini"
                onClick={() => copyText(created.code, setInviteMsg)}
              >
                复制
              </button>
            </div>
          )}

          {inviteMsg && <p className="panel-hint">{inviteMsg}</p>}

          <form className="invite-form" onSubmit={createInvite}>
            <label className="form-row">
              <span className="form-label">绑定邮箱（可选）</span>
              <input
                type="email"
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                placeholder="留空则不限邮箱"
              />
            </label>
            <label className="form-row">
              <span className="form-label">可用次数</span>
              <input
                type="number"
                min={1}
                max={100}
                value={inviteUses}
                onChange={(e) => setInviteUses(e.target.value)}
              />
            </label>
            <label className="form-row">
              <span className="form-label">有效期（天）</span>
              <input
                type="number"
                min={1}
                max={365}
                value={inviteDays}
                onChange={(e) => setInviteDays(e.target.value)}
                placeholder="留空长期有效"
              />
            </label>
            <button type="submit" className="primary-btn">
              生成邀请码
            </button>
          </form>

          {invites.length === 0 ? (
            <p className="panel-hint">还没有邀请码。</p>
          ) : (
            <table className="admin-table">
              <thead>
                <tr>
                  <th>邀请码</th>
                  <th>绑定邮箱</th>
                  <th>已用 / 可用</th>
                  <th>状态</th>
                  <th>使用者</th>
                  <th>有效期至</th>
                  <th className="actions">操作</th>
                </tr>
              </thead>
              <tbody>
                {invites.map((invite) => (
                  <tr key={invite.id}>
                    <td>
                      <code className="invite-code">{invite.code}</code>
                    </td>
                    <td>{invite.email ?? '不限'}</td>
                    <td>
                      {invite.used_count} / {invite.max_uses}
                    </td>
                    <td>
                      <span className={INVITE_TAGS[invite.status]}>
                        {INVITE_LABELS[invite.status]}
                      </span>
                    </td>
                    <td>{invite.used_by.length > 0 ? invite.used_by.join('、') : '—'}</td>
                    <td>{invite.expires_at ? fmtTime(invite.expires_at) : '长期'}</td>
                    <td className="actions">
                      {invite.status === 'revoked' ? (
                        <span className="panel-hint">—</span>
                      ) : confirmInviteId === invite.id ? (
                        <div className="row-actions">
                          <button
                            type="button"
                            className="link-btn danger"
                            onClick={() => revokeInvite(invite)}
                          >
                            确认作废
                          </button>
                          <button
                            type="button"
                            className="link-btn"
                            onClick={() => setConfirmInviteId(null)}
                          >
                            取消
                          </button>
                        </div>
                      ) : (
                        <div className="row-actions">
                          <button
                            type="button"
                            className="link-btn danger"
                            onClick={() => setConfirmInviteId(invite.id)}
                          >
                            作废
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          <p className="panel-hint">
            邀请码只在这里显示明文，请生成后立即复制发给对应用户。第一个注册的账号会自动成为管理员，不需要邀请码。
          </p>
        </>
      )}

      {tab === 'audit' && (
        <>
          <form className="audit-filters" onSubmit={submitAudit}>
            <select
              value={auditForm.action}
              onChange={(e) => setAuditForm({ ...auditForm, action: e.target.value })}
              aria-label="按动作筛选"
            >
              <option value="">全部动作</option>
              {Object.entries(ACTION_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
            <input
              type="search"
              value={auditForm.actor}
              onChange={(e) => setAuditForm({ ...auditForm, actor: e.target.value })}
              placeholder="操作人邮箱"
              aria-label="按操作人筛选"
            />
            <input
              type="date"
              value={auditForm.start}
              onChange={(e) => setAuditForm({ ...auditForm, start: e.target.value })}
              aria-label="开始日期"
            />
            <input
              type="date"
              value={auditForm.end}
              onChange={(e) => setAuditForm({ ...auditForm, end: e.target.value })}
              aria-label="结束日期"
            />
            <button type="submit" className="primary-btn">
              查询
            </button>
            <button type="button" className="ghost-btn" onClick={resetAudit}>
              重置
            </button>
          </form>

          {logMsg && <p className="panel-hint">{logMsg}</p>}

          {logs.length === 0 ? (
            <p className="panel-hint">{logLoading ? '正在加载…' : '没有符合条件的操作记录。'}</p>
          ) : (
            <table className="admin-table">
              <thead>
                <tr>
                  <th>时间</th>
                  <th>操作人</th>
                  <th>动作</th>
                  <th>对象</th>
                  <th>详情</th>
                  <th>IP</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((log) => (
                  <tr key={log.id}>
                    <td>{fmtTime(log.created_at)}</td>
                    <td>{log.actor_email ?? '已删除管理员'}</td>
                    <td>{ACTION_LABELS[log.action] ?? log.action}</td>
                    <td>
                      {log.target_type ? `${log.target_type} #${log.target_id ?? '—'}` : '—'}
                    </td>
                    <td className="audit-detail" title={detailText(log.detail)}>
                      {detailText(log.detail)}
                    </td>
                    <td>{log.ip ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {logs.length < logTotal && (
            <button type="button" className="ghost-btn" disabled={logLoading} onClick={loadMoreLogs}>
              {logLoading ? '加载中…' : `加载更多（已显示 ${logs.length} / ${logTotal}）`}
            </button>
          )}

          <p className="panel-hint">
            审计只记录管理员操作，普通用户的聊天、附件和设置变更不写入。
          </p>
        </>
      )}
    </div>
  )
}
