import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { api } from '../api/client'
import type { Session } from '../types'

interface Props {
  sessions: Session[]
  currentId: number | null
  onSelect: (id: number) => void
  onCreate: () => void
  onRename: (session: Session, title: string) => void
  onTogglePin: (session: Session) => void
  onDelete: (session: Session) => void
  user: string
  onOpenSettings: () => void
  isAdmin: boolean
  onOpenAdmin: () => void
  width: number
  onResizeStart: (event: React.MouseEvent) => void
  /** 小屏抽屉：是否展开 */
  open: boolean
  onClose: () => void
  /** 收起边栏（桌面端） */
  onCollapse: () => void
}

/** 左侧会话列表：置顶优先，悬停显示操作。 */
export default function SessionList({
  sessions,
  currentId,
  onSelect,
  onCreate,
  onRename,
  onTogglePin,
  onDelete,
  user,
  onOpenSettings,
  isAdmin,
  onOpenAdmin,
  width,
  onResizeStart,
  open,
  onClose,
  onCollapse,
}: Props) {
  /** 正在重命名的会话；标题变成输入框并全选 */
  const [editingId, setEditingId] = useState<number | null>(null)
  const [draft, setDraft] = useState('')
  /** 防止 Enter 之后 blur 再提交一次 */
  const finishing = useRef(false)
  /** 待确认删除的会话 */
  const [deleting, setDeleting] = useState<Session | null>(null)
  /** 按标题或对话内容搜索聊天记录 */
  const [query, setQuery] = useState('')
  /** 搜索走服务端：标题和消息正文都匹配，结果里带命中的那句话 */
  const [results, setResults] = useState<Session[] | null>(null)
  const [searching, setSearching] = useState(false)
  /** 三个点展开的会话操作菜单：固定定位，避免被滚动区域裁剪 */
  const [menu, setMenu] = useState<{ id: number; top: number; right: number } | null>(null)

  useEffect(() => {
    if (!menu) return
    function close(event: MouseEvent) {
      if (!(event.target as HTMLElement).closest('.session-menu')) setMenu(null)
    }
    function dismiss() {
      setMenu(null)
    }
    document.addEventListener('mousedown', close)
    window.addEventListener('scroll', dismiss, true)
    window.addEventListener('resize', dismiss)
    return () => {
      document.removeEventListener('mousedown', close)
      window.removeEventListener('scroll', dismiss, true)
      window.removeEventListener('resize', dismiss)
    }
  }, [menu])

  // 输入停顿 250ms 后再查，避免每敲一个字都打一次接口
  useEffect(() => {
    const text = query.trim()
    if (!text) return
    let active = true
    const timer = window.setTimeout(() => {
      setSearching(true)
      api
        .listSessions(text)
        .then((list) => {
          if (active) setResults(list)
        })
        .catch(() => {
          if (active) setResults([])
        })
        .finally(() => {
          if (active) setSearching(false)
        })
    }, 250)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [query])

  function openMenu(event: React.MouseEvent<HTMLButtonElement>, session: Session) {
    event.stopPropagation()
    const rect = event.currentTarget.getBoundingClientRect()
    setMenu({
      id: session.id,
      top: Math.min(rect.bottom + 4, window.innerHeight - 140),
      right: Math.max(8, window.innerWidth - rect.right),
    })
  }

  const keyword = query.trim()
  const visibleSessions = keyword ? (results ?? []) : sessions
  const menuSession = menu ? sessions.find((item) => item.id === menu.id) ?? null : null

  function startRename(session: Session) {
    finishing.current = false
    setDraft(session.title)
    setEditingId(session.id)
  }

  function finishRename(session: Session, save: boolean) {
    if (finishing.current) return
    finishing.current = true
    const title = draft.trim()
    setEditingId(null)
    if (save && title && title !== session.title) onRename(session, title)
  }

  return (
    <aside className={open ? 'sidebar open' : 'sidebar'} style={{ width: `${width}px` }}>
      <div
        className="sidebar-resizer"
        role="separator"
        aria-orientation="vertical"
        aria-label="拖动调整记录面板宽度"
        onMouseDown={onResizeStart}
      />
      <button
        type="button"
        className="sidebar-close"
        onClick={onClose}
        aria-label="关闭聊天记录"
      >
        ×
      </button>
      <div className="sidebar-brand">
        <img className="sidebar-logo" src="/logo.png" alt="易通 Logo" />
        <span className="sidebar-brand-name">易通</span>
        <button
          type="button"
          className="sidebar-collapse"
          title="收起边栏"
          aria-label="收起边栏"
          onClick={onCollapse}
        >
          <CollapseIcon />
        </button>
      </div>

      <button type="button" className="new-session" onClick={onCreate}>
        ＋ 新会话
      </button>

      <div className="sidebar-search">
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="搜索聊天记录"
          aria-label="搜索聊天记录"
        />
        {query && (
          <button type="button" aria-label="清空搜索" onClick={() => setQuery('')}>
            ×
          </button>
        )}
      </div>

      <div className="sidebar-label">聊天记录</div>

      <div className="session-list">
        {sessions.length === 0 && !keyword && <p className="session-empty">还没有会话</p>}
        {keyword && (searching || results === null) && (
          <p className="session-empty">搜索中…</p>
        )}
        {keyword && !searching && results !== null && visibleSessions.length === 0 && (
          <p className="session-empty">没有匹配的聊天记录</p>
        )}

        {visibleSessions.map((s) => (
          <div
            key={s.id}
            className={s.id === currentId ? 'session-item on' : 'session-item'}
            onClick={() => {
              if (editingId !== s.id) onSelect(s.id)
            }}
          >
            {editingId === s.id ? (
              <input
                className="session-rename"
                value={draft}
                autoFocus
                onFocus={(e) => e.currentTarget.select()}
                onClick={(e) => e.stopPropagation()}
                onChange={(e) => setDraft(e.target.value)}
                onBlur={() => finishRename(s, true)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    finishRename(s, true)
                  } else if (e.key === 'Escape') {
                    e.preventDefault()
                    finishRename(s, false)
                  }
                }}
              />
            ) : (
              <span className="session-main">
                <span className="session-title">
                  {s.is_pinned && <span className="pin">置顶</span>}
                  {s.title}
                </span>
                {keyword && s.match && <span className="session-match">{s.match}</span>}
              </span>
            )}

            {editingId !== s.id && (
              <button
                type="button"
                className="session-more"
                title="更多操作"
                aria-label="更多操作"
                onClick={(e) => openMenu(e, s)}
              >
                ⋯
              </button>
            )}
          </div>
        ))}
      </div>

      {/* 侧栏有 backdrop-filter，fixed 子元素会被它当成包含块；挂到 body 上才不会被带偏 */}
      {menu &&
        menuSession &&
        createPortal(
          <div
            className="session-menu"
            style={{ top: menu.top, right: menu.right }}
            onClick={(event) => event.stopPropagation()}
          >
            <button
              type="button"
              onClick={() => {
                setMenu(null)
                startRename(menuSession)
              }}
            >
              重命名
            </button>
            <button
              type="button"
              onClick={() => {
                setMenu(null)
                onTogglePin(menuSession)
              }}
            >
              {menuSession.is_pinned ? '取消置顶' : '置顶'}
            </button>
            <button
              type="button"
              className="danger"
              onClick={() => {
                setMenu(null)
                setDeleting(menuSession)
              }}
            >
              删除
            </button>
          </div>,
          document.body,
        )}

      {deleting && (
        <div className="session-confirm-mask" onClick={() => setDeleting(null)}>
          <div
            className="session-confirm"
            role="dialog"
            aria-modal="true"
            aria-labelledby="session-confirm-title"
            onClick={(e) => e.stopPropagation()}
          >
            <h4 id="session-confirm-title">删除会话</h4>
            <p>删除「{deleting.title}」？聊天记录会一起删除，操作不可撤销。</p>
            <div className="session-confirm-actions">
              <button
                type="button"
                className="session-confirm-cancel"
                onClick={() => setDeleting(null)}
              >
                取消
              </button>
              <button
                type="button"
                className="session-confirm-danger"
                onClick={() => {
                  const target = deleting
                  setDeleting(null)
                  onDelete(target)
                }}
              >
                删除
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="sidebar-bottom">
        <span className="user-email">{user}</span>
        <div className="bottom-ops">
          {isAdmin && (
            <button type="button" className="settings-btn" title="管理员面板" onClick={onOpenAdmin}>
              <AdminIcon />
            </button>
          )}
          <button type="button" className="settings-btn" title="设置" onClick={onOpenSettings}>
            ⚙
          </button>
        </div>
      </div>
    </aside>
  )
}

function CollapseIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="16"
      height="16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <rect x="3" y="4" width="18" height="16" rx="2.5" />
      <path d="M9 4v16" />
      <path d="M15.5 9.5 13 12l2.5 2.5" />
    </svg>
  )
}

function AdminIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="16"
      height="16"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="8" r="3.2" />
      <path d="M5.5 20c0-3.6 2.9-5.8 6.5-5.8s6.5 2.2 6.5 5.8" />
    </svg>
  )
}
