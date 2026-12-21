import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { QuotaSettings, SiteUsage } from '../types'

/** token 数转成好读的格式：一万以下直接显示，以上按「万」保留一位小数。 */
function fmt(value: number): string {
  if (value >= 10000) return `${(value / 10000).toFixed(1)} 万`
  return String(value)
}

/** 用量配额 + 今日实时统计；管理员账号不写 usage_daily，所以列表里没有管理员。 */
export default function UsagePanel() {
  const [quota, setQuota] = useState<QuotaSettings | null>(null)
  const [usage, setUsage] = useState<SiteUsage | null>(null)
  const [userWan, setUserWan] = useState('')
  const [siteWan, setSiteWan] = useState('')
  const [msg, setMsg] = useState('')
  const [msgOk, setMsgOk] = useState(false)
  const [loading, setLoading] = useState(false)

  function applyQuota(next: QuotaSettings) {
    setQuota(next)
    setUserWan(String(next.user_daily_tokens / 10000))
    setSiteWan(String(next.site_daily_tokens / 10000))
  }

  async function load() {
    setLoading(true)
    setMsg('')
    try {
      applyQuota(await api.getQuotas())
    } catch {
      setMsgOk(false)
      setMsg('读取失败')
      setLoading(false)
      return
    }

    try {
      setUsage(await api.getUsage())
    } catch {
      setMsgOk(false)
      setMsg('用量统计读取失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    // 首屏加载：不在这里同步 setState，避免级联渲染
    let active = true
    async function first() {
      try {
        const next = await api.getQuotas()
        if (!active) return
        applyQuota(next)
        const stats = await api.getUsage()
        if (active) setUsage(stats)
      } catch {
        if (active) {
          setMsgOk(false)
          setMsg('读取失败')
        }
      }
    }
    void first()
    return () => {
      active = false
    }
  }, [])

  async function save() {
    const userTokens = Math.round(Number(userWan) * 10000)
    const siteTokens = Math.round(Number(siteWan) * 10000)
    if (
      !Number.isFinite(userTokens) ||
      userTokens <= 0 ||
      !Number.isFinite(siteTokens) ||
      siteTokens <= 0
    ) {
      setMsgOk(false)
      setMsg('请填写大于 0 的数字')
      return
    }

    try {
      const next = await api.updateQuotas({
        user_daily_tokens: userTokens,
        site_daily_tokens: siteTokens,
      })
      applyQuota(next)
      setMsgOk(true)
      setMsg('已保存')
    } catch {
      setMsgOk(false)
      setMsg('保存失败')
    }
  }

  if (!quota) return <p className={msg ? 'panel-error' : 'panel-hint'}>{msg || '正在加载…'}</p>

  const siteUsed = usage?.site_tokens ?? 0
  const siteLeft = Math.max(0, quota.site_daily_tokens - siteUsed)
  const percent =
    quota.site_daily_tokens > 0
      ? Math.min(100, Math.round((siteUsed / quota.site_daily_tokens) * 100))
      : 0
  const barClass =
    percent >= 100 ? 'usage-bar-fill full' : percent >= 80 ? 'usage-bar-fill high' : 'usage-bar-fill'

  return (
    <div>
      <div className="panel-head">
        <h3 className="panel-title">用量</h3>
        <button type="button" className="ghost-btn" disabled={loading} onClick={load}>
          {loading ? '刷新中…' : '刷新'}
        </button>
      </div>

      <div className="usage-card">
        <div className="usage-card-head">
          <span>今日用量（北京时间 {usage?.day ?? '—'}）</span>
          <span>{usage?.user_count ?? 0} 人使用</span>
        </div>

        <div className="usage-line">
          <span>全站已用</span>
          <span>
            {fmt(siteUsed)} / {fmt(quota.site_daily_tokens)}
          </span>
        </div>
        <div className="usage-bar">
          <div className={barClass} style={{ width: `${percent}%` }} />
        </div>
        <div className="usage-line">
          <span>全站剩余</span>
          <span>{fmt(siteLeft)}</span>
        </div>
        <div className="usage-line">
          <span>每人每天额度</span>
          <span>{fmt(quota.user_daily_tokens)}</span>
        </div>
      </div>

      {usage && usage.users.length > 0 ? (
        <table className="usage-table">
          <thead>
            <tr>
              <th>账号</th>
              <th>今日已用</th>
              <th>剩余</th>
            </tr>
          </thead>
          <tbody>
            {usage.users.map((row) => (
              <tr key={row.user_id}>
                <td>{row.email}</td>
                <td>{fmt(row.tokens)}</td>
                <td>{fmt(Math.max(0, quota.user_daily_tokens - row.tokens))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="panel-hint">今天还没有普通用户产生用量。</p>
      )}

      <h4 className="sub-title">修改配额</h4>

      <label className="form-row">
        <span className="form-label">每人每天额度（万 token）</span>
        <input
          type="number"
          min={1}
          step={1}
          value={userWan}
          onChange={(e) => setUserWan(e.target.value)}
        />
      </label>

      <label className="form-row">
        <span className="form-label">全站每天总额度（万 token）</span>
        <input
          type="number"
          min={1}
          step={1}
          value={siteWan}
          onChange={(e) => setSiteWan(e.target.value)}
        />
      </label>

      <button type="button" className="primary-btn" onClick={save}>
        保存配额
      </button>

      {msg ? (
        <p className={msgOk ? 'panel-ok' : 'panel-error'}>{msg}</p>
      ) : (
        <p className="panel-hint">管理员账号不计入统计，也不受额度限制。</p>
      )}

      <p className="panel-hint">
        达到额度后，用户请求会在调用模型前被拒绝，提示「今日免费额度已用尽，请明天再试」。额度按北京时间自然日重置。
      </p>
    </div>
  )
}
