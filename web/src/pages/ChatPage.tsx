import { lazy, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError, api, clearToken } from '../api/client'
import Composer from '../components/Composer'
import MessageList from '../components/MessageList'
import SessionList from '../components/SessionList'
import SettingsModal from '../components/SettingsModal'
import type { Attachment, AvailableModel, Message, Session, User } from '../types'
import { applyTheme } from '../theme'
import { applyFontSize } from '../font'
import './chat.css'

// 管理面板和管理员用户窗口只有管理员会打开，单独打包，普通用户不下载这部分代码
const AdminPanel = lazy(() => import('../components/AdminPanel'))
const UsersWindow = lazy(() => import('../components/UsersWindow'))

const MIN_SIDEBAR = 220
const MAX_SIDEBAR = 420
const DEFAULT_SIDEBAR = 268
const SIDEBAR_KEY = 'yitong_sidebar_width'
const SIDEBAR_COLLAPSED_KEY = 'yitong_sidebar_collapsed'
const SESSION_KEY = 'yitong_current_session'

function readSidebarWidth(): number {
  const stored = Number(localStorage.getItem(SIDEBAR_KEY))
  if (Number.isFinite(stored) && stored >= MIN_SIDEBAR && stored <= MAX_SIDEBAR) {
    return stored
  }
  return DEFAULT_SIDEBAR
}

/** 边栏收起状态也记住，免得每次打开都要重新收 */
function readSidebarCollapsed(): boolean {
  return localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === '1'
}

/** 刷新后回到上次打开的会话 */
function readCurrentSession(): number | null {
  const stored = Number(localStorage.getItem(SESSION_KEY))
  return Number.isInteger(stored) && stored > 0 ? stored : null
}

/** 展开边栏的图标：和边栏里的收起图标方向相反 */
function PanelIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="17"
      height="17"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <rect x="3" y="4" width="18" height="16" rx="2.5" />
      <path d="M9 4v16" />
      <path d="M13 9.5 15.5 12 13 14.5" />
    </svg>
  )
}

export default function ChatPage() {
  const navigate = useNavigate()

  const [me, setMe] = useState<User | null>(null)
  const [sessions, setSessions] = useState<Session[]>([])
  const [currentId, setCurrentId] = useState<number | null>(readCurrentSession)
  const [messages, setMessages] = useState<Message[]>([])
  const [sending, setSending] = useState(false)
  const [webSearch, setWebSearch] = useState(false)
  /** 聊天框快速切换模型：可用列表与当前选择 */
  const [availableModels, setAvailableModels] = useState<AvailableModel[]>([])
  const [currentModelId, setCurrentModelId] = useState<number | null>(null)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [adminOpen, setAdminOpen] = useState(false)
  const [usersOpen, setUsersOpen] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [maxInputTokens, setMaxInputTokens] = useState(0)
  /** 单轮附件 token 预算；超出时输入框上方提前提示 */
  const [attachmentBudget, setAttachmentBudget] = useState(3000)
  /** 后端 meta 告知本轮附件实际被截断 */
  const [attachmentNotice, setAttachmentNotice] = useState(false)
  /** 初始会话列表加载完成前不允许发送，避免拿旧数据库残留的会话 id 去请求 */
  const [ready, setReady] = useState(false)
  const [attachmentState, setAttachmentState] = useState<{
    sessionId: number | null
    items: Attachment[]
  }>({ sessionId: null, items: [] })
  const [uploading, setUploading] = useState(false)
  const [sidebarWidth, setSidebarWidth] = useState(readSidebarWidth)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(readSidebarCollapsed)
  const [error, setError] = useState('')

  const resizing = useRef(false)
  const widthRef = useRef(sidebarWidth)
  const messagesRef = useRef<HTMLDivElement>(null)
  const navRef = useRef<HTMLElement>(null)
  const tipTimer = useRef<number | null>(null)
  /** 只在「用户发送」时滚到底部；模型回复不动滚动位置 */
  const pendingScroll = useRef(false)
  /** 当前正在跑的流式请求，用于「停止生成」 */
  const abortRef = useRef<AbortController | null>(null)
  /** 会话 id 的最新值：流式结束后判断用户有没有切走 */
  const currentIdRef = useRef<number | null>(currentId)

  const [atBottom, setAtBottom] = useState(true)
  const [activeTurn, setActiveTurn] = useState(0)
  /** 正在流式输出的助手消息 id，输出完成前不显示复制和时间 */
  const [streamingId, setStreamingId] = useState<number | null>(null)
  /** 右侧导航圆点的悬浮提示：文本 + 相对消息区的纵向位置 */
  const [turnTip, setTurnTip] = useState<{ text: string; top: number } | null>(null)

  const userTurns = messages.filter((m) => m.role === 'user')
  // 只展示属于当前会话的附件，切换会话时旧列表自动隐藏
  const attachments = useMemo(
    () => (attachmentState.sessionId === currentId ? attachmentState.items : []),
    [attachmentState, currentId],
  )
  // 输入区只展示本轮待发送附件；已发送的挂在历史消息上
  const pendingAttachments = attachments.filter((item) => item.message_id === null)
  const attachmentsParsing = pendingAttachments.some(
    (item) => item.status === 'pending' || item.status === 'processing',
  )
  const attachmentTokens = pendingAttachments.reduce(
    (sum, item) => sum + (item.tokens ?? 0),
    0,
  )

  useLayoutEffect(() => {
    if (!pendingScroll.current) return
    pendingScroll.current = false
    const box = messagesRef.current
    if (!box) return
    box.scrollTop = box.scrollHeight
    // 刷新后默认停在最新一条：先按滚动位置算，再显式落到最后一个提问上，
    // 避免浏览器恢复旧滚动位置时导航停在第一个点
    handleScroll()
    setActiveTurn(Math.max(0, messages.filter((m) => m.role === 'user').length - 1))
    // 图片和 markdown 渲染完高度会变，下一帧再压一次到底部
    const frame = window.requestAnimationFrame(() => {
      const current = messagesRef.current
      if (current) current.scrollTop = current.scrollHeight
    })
    return () => window.cancelAnimationFrame(frame)
  }, [messages, sending])

  // 消息变化（新回复、切换会话）后重新判断是否在底部
  useEffect(() => {
    handleScroll()
  }, [messages])

  useEffect(() => {
    currentIdRef.current = currentId
    if (currentId === null) localStorage.removeItem(SESSION_KEY)
    else localStorage.setItem(SESSION_KEY, String(currentId))
  }, [currentId])

  // 切换会话时读取该会话的附件（setState 都在异步回调里）
  useEffect(() => {
    if (currentId === null) return
    let cancelled = false
    api
      .listAttachments(currentId)
      .then((items) => {
        if (!cancelled) setAttachmentState({ sessionId: currentId, items })
      })
      .catch(() => {
        if (!cancelled) setAttachmentState({ sessionId: currentId, items: [] })
      })
    return () => {
      cancelled = true
    }
  }, [currentId])

  // 有附件还在解析时定时刷新状态
  useEffect(() => {
    if (currentId === null) return
    const pending = attachments.some(
      (item) => item.status === 'pending' || item.status === 'processing',
    )
    if (!pending) return

    const timer = window.setInterval(() => {
      api
        .listAttachments(currentId)
        .then((items) => setAttachmentState({ sessionId: currentId, items }))
        .catch(() => {
          // 轮询失败下一轮再试
        })
    }, 1500)
    return () => window.clearInterval(timer)
  }, [currentId, attachments])

  useEffect(
    () => () => {
      if (tipTimer.current) window.clearTimeout(tipTimer.current)
    },
    [],
  )

  function handleScroll() {
    const box = messagesRef.current
    if (!box) return
    const atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 40
    setAtBottom(atEnd)

    const nodes = box.querySelectorAll<HTMLElement>('[data-role="user"]')
    if (atEnd && nodes.length > 0) {
      // 已经在最底部：长回答会把最后一条提问顶到视口上方，按位置算会错一格
      setActiveTurn(nodes.length - 1)
    } else {
      // 其余情况以视口上方三分之一为界，最后一个越线的提问就是当前位置
      let current = 0
      nodes.forEach((node, index) => {
        if (node.offsetTop - box.scrollTop <= box.clientHeight / 3) current = index
      })
      setActiveTurn(current)
    }
    // 滚动时收起提示；没有提示时返回原值，避免多余的渲染
    setTurnTip((tip) => (tip ? null : tip))
  }

  function scrollToBottom() {
    const box = messagesRef.current
    if (box) box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' })
  }

  /** 点右侧圆点：把对应的用户提问滚到顶部附近 */
  function scrollToTurn(index: number) {
    const box = messagesRef.current
    if (!box) return
    const node = box.querySelectorAll<HTMLElement>('[data-role="user"]')[index]
    if (!node) return
    hideTip()
    box.scrollTo({ top: Math.max(0, node.offsetTop - 16), behavior: 'smooth' })
  }

  /** 悬停约 0.3 秒后再显示提问内容，避免划过时就闪 */
  function showTip(index: number, el: HTMLElement) {
    const nav = navRef.current
    const text = userTurns[index]?.content ?? ''
    if (!nav || !text) return
    if (tipTimer.current) window.clearTimeout(tipTimer.current)
    tipTimer.current = window.setTimeout(() => {
      setTurnTip({
        text: text.length > 80 ? `${text.slice(0, 80)}…` : text,
        top: nav.offsetTop + el.offsetTop + el.offsetHeight / 2,
      })
    }, 180)
  }

  function hideTip() {
    if (tipTimer.current) window.clearTimeout(tipTimer.current)
    tipTimer.current = null
    setTurnTip(null)
  }

  useEffect(() => {
    function handleMove(event: MouseEvent) {
      if (!resizing.current) return
      const next = Math.min(MAX_SIDEBAR, Math.max(MIN_SIDEBAR, event.clientX))
      widthRef.current = next
      setSidebarWidth(next)
    }

    function handleUp() {
      if (!resizing.current) return
      resizing.current = false
      document.body.style.cursor = ''
      document.body.style.userSelect = ''
      localStorage.setItem(SIDEBAR_KEY, String(widthRef.current))
    }

    window.addEventListener('mousemove', handleMove)
    window.addEventListener('mouseup', handleUp)
    return () => {
      window.removeEventListener('mousemove', handleMove)
      window.removeEventListener('mouseup', handleUp)
    }
  }, [])

  function startResize(event: React.MouseEvent) {
    event.preventDefault()
    resizing.current = true
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'
  }

  function handleAuthError(err: unknown) {
    if (err instanceof ApiError && err.status === 401) {
      clearToken()
      navigate('/login', { replace: true })
      return true
    }
    return false
  }

  useEffect(() => {
    async function load() {
      try {
        const [user, list, limits] = await Promise.all([
          api.me(),
          api.listSessions(),
          api.getLimits().catch(() => null),
        ])
        setMe(user)
        setSessions(list)
        if (limits) {
          setMaxInputTokens(limits.max_input_tokens)
          setAttachmentBudget(limits.attachment_token_budget)
        }

        // 刷新后回到上次打开的会话；会话已被删除或换了数据库就留在新对话
        const saved = readCurrentSession()
        if (saved !== null && list.some((item) => item.id === saved)) {
          pendingScroll.current = true
          setCurrentId(saved)
          setMessages(await api.listMessages(saved))
        } else {
          // localStorage 里还是旧库的会话 id：清掉，否则发送时会报「会话不存在」
          setCurrentId(null)
        }

        // 登录后同步账号里的外观与联网偏好；模型选择只对管理员有意义
        const [settings, available] = await Promise.all([
          api.getSettings(),
          user.role === 'admin'
            ? api.listAvailableModels().catch(() => null)
            : Promise.resolve(null),
        ])
        applyTheme(settings.theme)
        applyFontSize(settings.font_size)
        setWebSearch(settings.web_search)
        if (available) {
          setAvailableModels(available.models)
          setCurrentModelId(available.current_id)
        }
      } catch (err) {
        if (!handleAuthError(err)) {
          setError('加载失败，请刷新重试')
        }
      } finally {
        setReady(true)
      }
    }
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function openSession(id: number) {
    setSidebarOpen(false)
    setCurrentId(id)
    setError('')
    try {
      // 打开会话直接看到最新几条，不用手动往下翻
      pendingScroll.current = true
      setMessages(await api.listMessages(id))
    } catch (err) {
      if (!handleAuthError(err)) setError('读取会话失败')
    }
  }

  async function refreshSessions() {
    try {
      setSessions(await api.listSessions())
    } catch {
      // 列表刷新失败不打断主流程
    }
  }

  /** 新会话：只清空当前视图，不建库；真正的会话在发送第一条消息时才创建 */
  function handleCreate() {
    if (sending) return
    setSidebarOpen(false)
    setCurrentId(null)
    setMessages([])
    setError('')
  }

  async function handleSend(text: string) {
    if (!ready) return
    // 乐观更新：先把用户这句话和助手占位画出来，正文随后逐段填
    const tempUserId = -Date.now()
    const tempAiId = tempUserId - 1
    const now = new Date().toISOString()
    pendingScroll.current = true
    setMessages((prev) => [
      ...prev,
      {
        id: tempUserId,
        role: 'user',
        content: text,
        sources: [],
        attachments: [],
        created_at: now,
      },
      {
        id: tempAiId,
        role: 'assistant',
        content: '',
        sources: [],
        attachments: [],
        created_at: now,
      },
    ])

    setSending(true)
    setStreamingId(tempAiId)
    setError('')
    setAttachmentNotice(false)

    // 发出去的内容在这里定稿：之后在输入框里的修改只属于下一条
    const controller = new AbortController()
    abortRef.current = controller
    let sessionId = currentId
    const attachmentIds = pendingAttachments.map((item) => item.id)

    try {
      await api.chatStream(
        text,
        currentId,
        webSearch,
        attachmentIds,
        {
          onMeta: (meta) => {
            sessionId = meta.session_id
            // 同步写 ref：流结束时要用它判断要不要刷新消息，不能等 effect
            currentIdRef.current = meta.session_id
            setCurrentId(meta.session_id)
            setAttachmentNotice(Boolean(meta.attachment_truncated))
            setMessages((prev) =>
              prev.map((m) => (m.id === tempAiId ? { ...m, sources: meta.sources } : m)),
            )
          },
          onDelta: (chunk) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === tempAiId ? { ...m, content: m.content + chunk } : m)),
            )
          },
          onError: (message) => setError(message),
        },
        controller.signal,
      )

      // 用服务端的正式记录替换占位消息；用户已经切走会话就不要覆盖别人的内容
      if (sessionId !== null && currentIdRef.current === sessionId) {
        try {
          setMessages(await api.listMessages(sessionId))
        } catch {
          // 忽略：流式内容已经在界面上
        }
        // 已发送附件从输入区移到对应消息下面
        await refreshAttachments(sessionId)
      }
      await refreshSessions()
    } catch (err) {
      // 用户点「停止」：保留已经输出的内容，不弹错误
      if (err instanceof Error && err.name === 'AbortError') {
        setMessages((prev) => prev.filter((m) => !(m.id === tempAiId && !m.content)))
      } else if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : '发送失败，请稍后再试')
        // 只清掉还没拿到任何内容的占位气泡，已经流出来的内容保留
        setMessages((prev) => prev.filter((m) => !(m.id === tempAiId && !m.content)))
      }
    } finally {
      abortRef.current = null
      setSending(false)
      setStreamingId(null)
    }
  }

  /** 停止生成：断开流式连接，后端会在断开时把已生成的内容存下来 */
  function handleStop() {
    abortRef.current?.abort()
  }

  /** 上传对话附件：还没有会话时先建一个，附件只在这个会话里检索 */
  async function handleUploadFiles(files: FileList) {
    if (sending || uploading) return
    setUploading(true)
    setError('')
    try {
      let sid = currentId
      if (sid === null) {
        const created = await api.createSession('附件对话')
        sid = created.id
        setCurrentId(sid)
        await refreshSessions()
      }

      for (const file of Array.from(files)) {
        await api.uploadAttachment(sid, file)
      }
      setAttachmentState({ sessionId: sid, items: await api.listAttachments(sid) })
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : '附件上传失败')
      }
    } finally {
      setUploading(false)
    }
  }

  async function refreshAttachments(sessionId: number) {
    try {
      setAttachmentState({
        sessionId,
        items: await api.listAttachments(sessionId),
      })
    } catch {
      // 刷新失败不打断聊天，下次切换会话会重新加载
    }
  }

  async function handleDeleteAttachment(item: Attachment) {
    if (!currentId) return
    try {
      await api.deleteAttachment(currentId, item.id)
      setAttachmentState({
        sessionId: currentId,
        items: await api.listAttachments(currentId),
      })
    } catch (err) {
      if (!handleAuthError(err)) setError('附件删除失败')
    }
  }

  /** 联网开关存进账号设置，换浏览器或刷新都保持 */
  function handleWebSearchChange(value: boolean) {
    setWebSearch(value)
    api.updateSettings({ web_search: value }).catch(() => {
      // 同步失败不打断当前使用，下次刷新会回到账号里的值
    })
  }

  /** 聊天框切换模型：只改个人偏好，不影响全局默认；下一轮请求生效 */
  async function handleModelChange(id: number) {
    const previous = currentModelId
    setCurrentModelId(id)
    try {
      await api.updateSettings({ model_id: id })
    } catch (err) {
      setCurrentModelId(previous)
      if (!handleAuthError(err)) setError('切换模型失败')
    }
  }

  /** 当前模型的深度思考设置：模型选择器只对管理员开放 */
  async function handleThinkingChange(
    id: number,
    patch: { thinking_enabled?: boolean; thinking_effort?: 'high' | 'max' },
  ) {
    try {
      const updated = await api.updateCatalogModel(id, patch)
      setAvailableModels((list) =>
        list.map((item) =>
          item.id === id
            ? {
                ...item,
                thinking_enabled: updated.thinking_enabled,
                thinking_effort: updated.thinking_effort,
              }
            : item,
        ),
      )
    } catch (err) {
      if (!handleAuthError(err)) setError('思考设置保存失败')
    }
  }

  /** 删除一条提问和它对应的回答 */
  async function handleDeleteExchange(message: Message) {
    if (!currentId || sending) return
    if (!window.confirm('删除这条提问和对应的回答？')) return
    try {
      await api.deleteMessage(currentId, message.id, 'pair')
      setMessages(await api.listMessages(currentId))
      await refreshAttachments(currentId)
      await refreshSessions()
    } catch (err) {
      if (!handleAuthError(err)) setError('删除失败')
    }
  }

  /** 重试：删掉这一轮问答，再用原问题重新回答；不是最后一轮会连带删掉后面的对话 */
  async function handleRetry(message: Message) {
    if (!currentId || sending) return
    const index = messages.findIndex((m) => m.id === message.id)
    if (index < 0) return

    let userIndex = index - 1
    while (userIndex >= 0 && messages[userIndex].role !== 'user') userIndex -= 1
    if (userIndex < 0) return

    const question = messages[userIndex].content
    const isLast = index === messages.length - 1
    if (
      !isLast &&
      !window.confirm('重试会删除这条回答及之后的全部对话，再用原问题重新回答。继续？')
    ) {
      return
    }

    try {
      await api.deleteMessage(currentId, messages[userIndex].id, isLast ? 'pair' : 'from')
      setMessages(await api.listMessages(currentId))
      await refreshSessions()
    } catch (err) {
      if (!handleAuthError(err)) {
        // 常见原因是列表里还有临时消息（负数 id），刷新一次就能恢复
        setError('重试失败：旧记录可能已变化，已刷新消息')
        try {
          setMessages(await api.listMessages(currentId))
        } catch {
          // 刷新也失败就保持现状
        }
      }
      return
    }

    await handleSend(question)
  }

  async function handleRename(session: Session, title: string) {
    try {
      await api.updateSession(session.id, { title })
      await refreshSessions()
    } catch (err) {
      if (!handleAuthError(err)) setError('重命名失败')
    }
  }

  async function handleTogglePin(session: Session) {
    try {
      await api.updateSession(session.id, { is_pinned: !session.is_pinned })
      await refreshSessions()
    } catch (err) {
      if (!handleAuthError(err)) setError('置顶失败')
    }
  }

  async function handleDelete(session: Session) {
    try {
      await api.deleteSession(session.id)
      if (currentId === session.id) {
        setCurrentId(null)
        setMessages([])
      }
      await refreshSessions()
    } catch (err) {
      if (!handleAuthError(err)) setError('删除失败')
    }
  }

  function handleLogout() {
    clearToken()
    navigate('/login', { replace: true })
  }

  return (
    <div className="chat-layout">
      {sidebarOpen && (
        <div className="sidebar-mask" onClick={() => setSidebarOpen(false)} aria-hidden="true" />
      )}

      {/* 收起后不再渲染整棵树；小屏抽屉打开时仍然要渲染 */}
      {(!sidebarCollapsed || sidebarOpen) && (
        <SessionList
          sessions={sessions}
          currentId={currentId}
          onSelect={openSession}
          onCreate={handleCreate}
          onRename={handleRename}
          onTogglePin={handleTogglePin}
          onDelete={handleDelete}
          user={me?.email ?? ''}
          onOpenSettings={() => {
            setUsersOpen(false)
            setSettingsOpen(true)
          }}
          isAdmin={me?.role === 'admin'}
          onOpenAdmin={() => {
            setUsersOpen(false)
            setAdminOpen(true)
          }}
          width={sidebarWidth}
          onResizeStart={startResize}
          open={sidebarOpen}
          onClose={() => setSidebarOpen(false)}
          onCollapse={() => {
            setSidebarCollapsed(true)
            localStorage.setItem(SIDEBAR_COLLAPSED_KEY, '1')
          }}
        />
      )}

      <main className="chat-main">
        <header className="chat-header">
          {sidebarCollapsed && (
            <button
              type="button"
              className="sidebar-expand"
              title="展开边栏"
              aria-label="展开边栏"
              onClick={() => {
                setSidebarCollapsed(false)
                localStorage.setItem(SIDEBAR_COLLAPSED_KEY, '0')
              }}
            >
              <PanelIcon />
            </button>
          )}
          <button
            type="button"
            className="chat-menu"
            aria-label="打开聊天记录"
            onClick={() => setSidebarOpen(true)}
          >
            <svg
              viewBox="0 0 24 24"
              width="18"
              height="18"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              aria-hidden="true"
            >
              <path d="M4 6h16" />
              <path d="M4 12h16" />
              <path d="M4 18h16" />
            </svg>
          </button>
          <span className="chat-title">
            {sessions.find((s) => s.id === currentId)?.title ?? '新对话'}
          </span>
          {me?.role === 'admin' && <span className="role-badge">管理员</span>}
        </header>

        {error && <div className="chat-error">{error}</div>}

        <div className="messages-area">
          <MessageList
            messages={messages}
            sending={sending}
            scrollRef={messagesRef}
            onScroll={handleScroll}
            streamingId={streamingId}
            onRetry={handleRetry}
            onDeleteExchange={handleDeleteExchange}
          />

          {userTurns.length > 1 && (
            <nav className="turn-nav" ref={navRef} aria-label="提问导航">
              {userTurns.map((m, index) => (
                <button
                  key={m.id}
                  type="button"
                  className={index === activeTurn ? 'turn-dot on' : 'turn-dot'}
                  aria-label={`跳到第 ${index + 1} 个提问`}
                  onClick={() => scrollToTurn(index)}
                  onMouseEnter={(e) => showTip(index, e.currentTarget)}
                  onMouseLeave={hideTip}
                  onFocus={(e) => showTip(index, e.currentTarget)}
                  onBlur={hideTip}
                />
              ))}
            </nav>
          )}

          {turnTip && (
            <div className="turn-tip" style={{ top: turnTip.top }}>
              {turnTip.text}
            </div>
          )}

          {!atBottom && messages.length > 0 && (
            <button
              type="button"
              className="scroll-down"
              onClick={scrollToBottom}
              aria-label="回到最新消息"
              title="回到最新消息"
            >
              <svg
                viewBox="0 0 24 24"
                width="20"
                height="20"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M12 5v14" />
                <path d="m19 12-7 7-7-7" />
              </svg>
            </button>
          )}
        </div>

        <Composer
          sending={sending}
          onSend={handleSend}
          onStop={handleStop}
          onUpload={handleUploadFiles}
          uploading={uploading}
          parsing={attachmentsParsing}
          locked={!ready}
          webSearch={webSearch}
          onWebSearchChange={handleWebSearchChange}
          showModelPicker={me?.role === 'admin'}
          models={availableModels}
          currentModelId={currentModelId}
          onModelChange={handleModelChange}
          onThinkingChange={handleThinkingChange}
          maxInputTokens={maxInputTokens}
        >
          {(pendingAttachments.length > 0 || uploading) && (
            <div className="attachments">
              {pendingAttachments.map((item) => (
                <span
                  key={item.id}
                  className={item.status === 'failed' ? 'attachment-chip failed' : 'attachment-chip'}
                  title={item.error ?? item.filename}
                >
                  <span className="attachment-name">{item.filename}</span>
                  {(item.status === 'pending' || item.status === 'processing') && (
                    <span className="attachment-state">解析中…</span>
                  )}
                  {item.status === 'failed' && <span className="attachment-state">失败</span>}
                  <button
                    type="button"
                    className="attachment-remove"
                    aria-label={`移除 ${item.filename}`}
                    onClick={() => handleDeleteAttachment(item)}
                  >
                    ×
                  </button>
                </span>
              ))}
              {uploading && <span className="attachment-chip">上传中…</span>}
            </div>
          )}
          {attachmentTokens > attachmentBudget && (
            <p className="composer-limit">
              附件内容约 {attachmentTokens} token，超出单轮 {attachmentBudget} token
              预算，超出部分不会发送给模型。
            </p>
          )}
          {attachmentNotice && (
            <p className="composer-limit">
              附件内容较长，本轮已按上下文预算截断，回答可能没有覆盖全文。
            </p>
          )}
        </Composer>
      </main>

      {settingsOpen && me && (
        <SettingsModal
          user={me}
          onClose={() => setSettingsOpen(false)}
          onLogout={handleLogout}
        />
      )}

      {adminOpen && me?.role === 'admin' && (
        <Suspense fallback={null}>
          <AdminPanel
            onClose={() => setAdminOpen(false)}
            onOpenUsers={() => setUsersOpen(true)}
          />
        </Suspense>
      )}

      {usersOpen && me?.role === 'admin' && (
        <Suspense fallback={null}>
          <UsersWindow onClose={() => setUsersOpen(false)} />
        </Suspense>
      )}
    </div>
  )
}
