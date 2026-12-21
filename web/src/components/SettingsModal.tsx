import { useEffect, useState, type FormEvent } from 'react'
import { ApiError, api } from '../api/client'
import { applyTheme } from '../theme'
import { applyFontSize } from '../font'
import type { User, UserSettings } from '../types'
import './settings.css'

type Tab = 'account' | 'general'

interface Props {
  user: User
  onClose: () => void
  onLogout: () => void
}

export default function SettingsModal({ user, onClose, onLogout }: Props) {
  const [tab, setTab] = useState<Tab>('account')

  return (
    <div className="modal-mask">
      <div className="modal">
        <div className="modal-head">
          <span>设置</span>
          <button type="button" className="modal-close" onClick={onClose}>
            ×
          </button>
        </div>

        <div className="modal-body">
          <nav className="settings-nav">
            <button type="button" className={tab === 'account' ? 'on' : ''} onClick={() => setTab('account')}>
              账号
            </button>
            <button type="button" className={tab === 'general' ? 'on' : ''} onClick={() => setTab('general')}>
              通用设置
            </button>
          </nav>

          <section className="settings-panel">
            {tab === 'account' && <AccountPanel user={user} onLogout={onLogout} />}
            {tab === 'general' && <GeneralPanel />}
          </section>
        </div>
      </div>
    </div>
  )
}

/* ---------- 账号 ---------- */

function AccountPanel({ user, onLogout }: { user: User; onLogout: () => void }) {
  const [editing, setEditing] = useState(false)
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [msg, setMsg] = useState('')
  const [ok, setOk] = useState(false)
  const [saving, setSaving] = useState(false)

  function toggle() {
    setEditing(!editing)
    setMsg('')
    setCurrent('')
    setNext('')
    setConfirm('')
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setMsg('')
    setOk(false)
    if (next.length < 8) {
      setMsg('新密码至少 8 位')
      return
    }
    if (next !== confirm) {
      setMsg('两次输入的新密码不一致')
      return
    }
    if (current === next) {
      setMsg('新密码不能与当前密码相同')
      return
    }

    setSaving(true)
    try {
      await api.changePassword(current, next)
      setOk(true)
      setMsg('密码已修改，其他设备需要重新登录')
      setEditing(false)
      setCurrent('')
      setNext('')
      setConfirm('')
    } catch (err) {
      setMsg(err instanceof ApiError ? err.message : '修改失败，请稍后再试')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div>
      <h3 className="panel-title">账号</h3>
      <div className="row">
        <span>邮箱</span>
        <b>{user.email}</b>
      </div>
      <div className="row">
        <span>角色</span>
        <b>{user.role === 'admin' ? '管理员' : '用户'}</b>
      </div>
      <div className="row">
        <span>密码</span>
        <button type="button" className="ghost-btn mini" onClick={toggle}>
          {editing ? '取消' : '修改密码'}
        </button>
      </div>

      {editing && (
        <form className="password-form" onSubmit={submit}>
          <label className="form-row">
            <span className="form-label">当前密码</span>
            <input
              type="password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
              autoComplete="current-password"
              required
            />
          </label>
          <label className="form-row">
            <span className="form-label">新密码</span>
            <input
              type="password"
              value={next}
              onChange={(e) => setNext(e.target.value)}
              placeholder="至少 8 位，含字母和数字"
              autoComplete="new-password"
              required
            />
          </label>
          <label className="form-row">
            <span className="form-label">确认新密码</span>
            <input
              type="password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              autoComplete="new-password"
              required
            />
          </label>
          <button type="submit" className="primary-btn" disabled={saving}>
            {saving ? '保存中…' : '保存新密码'}
          </button>
          <span className="form-hint">修改成功后，当前设备保持登录，其他设备需要重新登录。</span>
        </form>
      )}

      {msg && <p className={ok ? 'panel-ok' : 'panel-error'}>{msg}</p>}

      <button type="button" className="danger-btn" onClick={onLogout}>
        退出登录
      </button>
    </div>
  )
}

/* ---------- 通用设置 ---------- */

function GeneralPanel() {
  const [settings, setSettings] = useState<UserSettings | null>(null)
  const [msg, setMsg] = useState('')
  const [msgOk, setMsgOk] = useState(false)
  const [fontPreview, setFontPreview] = useState<number | null>(null)

  useEffect(() => {
    api
      .getSettings()
      .then((next) => {
        setSettings(next)
        applyFontSize(next.font_size)
      })
      .catch(() => {
        setMsgOk(false)
        setMsg('读取设置失败')
      })
  }, [])

  async function update(patch: Partial<UserSettings>) {
    if (!settings) return
    const next = { ...settings, ...patch }
    setSettings(next)
    setMsg('')

    // 外观立即生效，再写库
    if (patch.theme) applyTheme(patch.theme)
    if (patch.font_size) applyFontSize(patch.font_size)

    try {
      await api.updateSettings(patch)
      setMsgOk(true)
      setMsg('已保存')
    } catch {
      setMsgOk(false)
      setMsg('保存失败')
    }
  }

  if (!settings) return <p className="panel-hint">正在加载…</p>

  return (
    <div>
      <h3 className="panel-title">通用设置</h3>

      <div className="row">
        <span>外观</span>
        <div className="seg">
          <button type="button" className={settings.theme === 'light' ? 'on' : ''} onClick={() => update({ theme: 'light' })}>
            浅色
          </button>
          <button type="button" className={settings.theme === 'dark' ? 'on' : ''} onClick={() => update({ theme: 'dark' })}>
            深色
          </button>
          <button type="button" className={settings.theme === 'system' ? 'on' : ''} onClick={() => update({ theme: 'system' })}>
            跟随系统
          </button>
        </div>
      </div>

      <div className="row">
        <span>字体大小</span>
        <div className="font-slider">
          <input
            type="range"
            min={12}
            max={24}
            step={1}
            value={fontPreview ?? settings.font_size}
            aria-label="字体大小"
            onChange={(e) => {
              const value = Number(e.target.value)
              setFontPreview(value)
              applyFontSize(value)
            }}
            onPointerUp={() => {
              if (fontPreview !== null) {
                const value = fontPreview
                setFontPreview(null)
                void update({ font_size: value })
              }
            }}
            onKeyUp={() => {
              if (fontPreview !== null) {
                const value = fontPreview
                setFontPreview(null)
                void update({ font_size: value })
              }
            }}
          />
          <b>{fontPreview ?? settings.font_size}px</b>
        </div>
      </div>

      {msg ? (
        <p className={msgOk ? 'panel-ok' : 'panel-error'}>{msg}</p>
      ) : (
        <p className="panel-hint">外观已保存到账号，换设备登录后同步。</p>
      )}
    </div>
  )
}
