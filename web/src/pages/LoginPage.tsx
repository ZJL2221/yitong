import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError, api } from '../api/client'
import './login.css'

export default function LoginPage() {
  const navigate = useNavigate()

  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const [inviteCode, setInviteCode] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [loading, setLoading] = useState(false)

  function switchMode(next: 'login' | 'register') {
    setMode(next)
    setError('')
    setNotice('')
    setConfirmPassword('')
    setShowPassword(false)
    setShowConfirm(false)
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError('')
    setNotice('')

    if (mode === 'register' && password !== confirmPassword) {
      setError('两次输入的密码不一致')
      return
    }

    setLoading(true)

    try {
      // 注册：只建账号，不登录；成功后切到登录页
      if (mode === 'register') {
        await api.register(email, password, inviteCode)
        setMode('login')
        setPassword('')
        setConfirmPassword('')
        setInviteCode('')
        setNotice('注册成功，请用刚才的邮箱登录')
        return
      }

      // 登录：拿 token 后跳聊天页
      await api.login(email, password)
      navigate('/chat', { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '网络异常，请稍后再试')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-wrap">
      <form className="login-card" onSubmit={handleSubmit} autoComplete="on">
        <div className="login-brand">
          <img className="login-logo" src="/logo.png" alt="易通 Logo" />
          <span className="login-brand-name">易通</span>
        </div>
        <p className="login-sub">移通校园智能助手</p>

        <div className="login-tabs">
          <button
            type="button"
            className={mode === 'login' ? 'tab on' : 'tab'}
            onClick={() => switchMode('login')}
          >
            登录
          </button>
          <button
            type="button"
            className={mode === 'register' ? 'tab on' : 'tab'}
            onClick={() => switchMode('register')}
          >
            注册
          </button>
        </div>

        <label className="field">
          <span>邮箱</span>
          <input
            type="email"
            name="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            autoComplete="username"
            required
          />
        </label>

        <label className="field">
          <span>密码</span>
          <div className="field-input">
            <input
              type={showPassword ? 'text' : 'password'}
              name="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={mode === 'register' ? '至少 8 位，含字母和数字' : '输入密码'}
              autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
              required
            />
            <button
              type="button"
              className="eye"
              onClick={() => setShowPassword((value) => !value)}
              aria-label={showPassword ? '隐藏密码' : '显示密码'}
              title={showPassword ? '隐藏密码' : '显示密码'}
            >
              {showPassword ? <EyeOffIcon /> : <EyeIcon />}
            </button>
          </div>
        </label>

        {mode === 'register' && (
          <label className="field">
            <span>确认密码</span>
            <div className="field-input">
              <input
                type={showConfirm ? 'text' : 'password'}
                name="confirm-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="再输入一次密码"
                autoComplete="new-password"
                required
              />
              <button
                type="button"
                className="eye"
                onClick={() => setShowConfirm((value) => !value)}
                aria-label={showConfirm ? '隐藏密码' : '显示密码'}
                title={showConfirm ? '隐藏密码' : '显示密码'}
              >
                {showConfirm ? <EyeOffIcon /> : <EyeIcon />}
              </button>
            </div>
          </label>
        )}

        {mode === 'register' && (
          <label className="field">
            <span>邀请码</span>
            <input
              type="text"
              value={inviteCode}
              onChange={(e) => setInviteCode(e.target.value)}
              placeholder="首个账号可留空，之后向管理员索取"
              autoComplete="off"
            />
          </label>
        )}

        {error && <div className="login-error">{error}</div>}
        {notice && <div className="login-notice">{notice}</div>}

        <button className="submit" type="submit" disabled={loading}>
          {loading ? '处理中…' : mode === 'login' ? '登录' : '注册'}
        </button>

        {mode === 'register' ? (
          <p className="login-tip">
            注册需要管理员发放的邀请码；第一个注册的账号会自动成为管理员。
          </p>
        ) : (
          <p className="login-tip">忘记密码请联系管理员重置。</p>
        )}
      </form>
    </div>
  )
}

function EyeIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12Z" />
      <circle cx="12" cy="12" r="2.8" />
    </svg>
  )
}

function EyeOffIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M3 3l18 18" />
      <path d="M10.6 6.1A9.9 9.9 0 0 1 12 6c6.4 0 10 6 10 6a17 17 0 0 1-3.2 3.9" />
      <path d="M6.4 8.2A17 17 0 0 0 2 12s3.6 6.5 10 6.5c1.5 0 2.9-.3 4.1-.9" />
    </svg>
  )
}
