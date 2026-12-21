import { useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import ContextPanel from './ContextPanel'
import KnowledgePanel from './KnowledgePanel'
import McpPanel from './McpPanel'
import ModelsPanel from './ModelsPanel'
import PersonalizationPanel from './PersonalizationPanel'
import SecurityPanel from './SecurityPanel'
import UsagePanel from './UsagePanel'
import './settings.css'

type Tab = 'models' | 'knowledge' | 'personal' | 'context' | 'mcp' | 'security' | 'usage'

const WINDOW_WIDTH = 1080
const WINDOW_HEIGHT = 720

function initialPos(): { x: number; y: number } {
  const width = Math.min(WINDOW_WIDTH, window.innerWidth - 24)
  const height = Math.min(WINDOW_HEIGHT, window.innerHeight - 40)
  return {
    x: Math.max(12, Math.round((window.innerWidth - width) / 2)),
    y: Math.max(12, Math.round((window.innerHeight - height) / 2)),
  }
}

interface Props {
  onClose: () => void
  /** 用户管理是独立窗口，入口放在列表最下面 */
  onOpenUsers: () => void
}

/** 管理员面板：标题栏拖动，右下角可拉伸。 */
export default function AdminPanel({ onClose, onOpenUsers }: Props) {
  const [tab, setTab] = useState<Tab>('models')
  const [pos, setPos] = useState(initialPos)
  const dragOffset = useRef<{ x: number; y: number } | null>(null)

  function startDrag(e: ReactPointerEvent<HTMLDivElement>) {
    if ((e.target as HTMLElement).closest('button')) return
    dragOffset.current = { x: e.clientX - pos.x, y: e.clientY - pos.y }
    e.currentTarget.setPointerCapture(e.pointerId)
  }

  function drag(e: ReactPointerEvent<HTMLDivElement>) {
    if (!dragOffset.current) return
    const maxX = window.innerWidth - 160
    const maxY = window.innerHeight - 56
    setPos({
      x: Math.min(Math.max(0, e.clientX - dragOffset.current.x), maxX),
      y: Math.min(Math.max(0, e.clientY - dragOffset.current.y), maxY),
    })
  }

  function endDrag(e: ReactPointerEvent<HTMLDivElement>) {
    dragOffset.current = null
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId)
    }
  }

  return (
    <div
      className="float-window admin-window"
      style={{ left: pos.x, top: pos.y }}
      role="dialog"
      aria-label="管理员面板"
    >
      <div
        className="float-head"
        onPointerDown={startDrag}
        onPointerMove={drag}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
      >
        <span>管理员面板</span>
        <button type="button" className="modal-close" onClick={onClose} aria-label="关闭管理员面板">
          ×
        </button>
      </div>

      <div className="float-body admin-body">
        <nav className="settings-nav">
          <button type="button" className={tab === 'models' ? 'on' : ''} onClick={() => setTab('models')}>
            模型
          </button>
          <button
            type="button"
            className={tab === 'knowledge' ? 'on' : ''}
            onClick={() => setTab('knowledge')}
          >
            文档管理
          </button>
          <button
            type="button"
            className={tab === 'personal' ? 'on' : ''}
            onClick={() => setTab('personal')}
          >
            个性化
          </button>
          <button
            type="button"
            className={tab === 'context' ? 'on' : ''}
            onClick={() => setTab('context')}
          >
            上下文管理
          </button>
          <button
            type="button"
            className={tab === 'mcp' ? 'on' : ''}
            onClick={() => setTab('mcp')}
          >
            MCP
          </button>
          <button
            type="button"
            className={tab === 'security' ? 'on' : ''}
            onClick={() => setTab('security')}
          >
            安全
          </button>
          <button type="button" className={tab === 'usage' ? 'on' : ''} onClick={() => setTab('usage')}>
            用量
          </button>
          <button type="button" className="nav-bottom" onClick={onOpenUsers}>
            用户管理
          </button>
        </nav>

        <section className="settings-panel">
          {tab === 'models' && <ModelsPanel />}
          {tab === 'knowledge' && <KnowledgePanel />}
          {tab === 'personal' && <PersonalizationPanel />}
          {tab === 'context' && <ContextPanel />}
          {tab === 'mcp' && <McpPanel />}
          {tab === 'security' && <SecurityPanel />}
          {tab === 'usage' && <UsagePanel />}
        </section>
      </div>
    </div>
  )
}
