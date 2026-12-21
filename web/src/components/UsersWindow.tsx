import { useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import UsersPanel from './UsersPanel'

const WINDOW_WIDTH = 920
const WINDOW_HEIGHT = 620

function initialPos(): { x: number; y: number } {
  const width = Math.min(WINDOW_WIDTH, window.innerWidth - 24)
  const height = Math.min(WINDOW_HEIGHT, window.innerHeight - 40)
  // 稍微错开管理员面板，让两个窗口的标题都能看到
  return {
    x: Math.min(
      Math.max(12, Math.round((window.innerWidth - width) / 2) + 80),
      Math.max(12, window.innerWidth - 200),
    ),
    y: Math.min(
      Math.max(12, Math.round((window.innerHeight - height) / 2) + 60),
      Math.max(12, window.innerHeight - 80),
    ),
  }
}

/**
 * 用户管理独立窗口：标题栏可拖动，右下角可拉伸。
 * 宽高交给 CSS resize，不写进 React style，避免重渲染把用户拉过的尺寸重置。
 */
export default function UsersWindow({ onClose }: { onClose: () => void }) {
  const [pos, setPos] = useState(initialPos)
  const dragOffset = useRef<{ x: number; y: number } | null>(null)

  function startDrag(e: ReactPointerEvent<HTMLDivElement>) {
    // 标题栏上的关闭按钮不触发拖动
    if ((e.target as HTMLElement).closest('button')) return
    dragOffset.current = { x: e.clientX - pos.x, y: e.clientY - pos.y }
    e.currentTarget.setPointerCapture(e.pointerId)
  }

  function drag(e: ReactPointerEvent<HTMLDivElement>) {
    if (!dragOffset.current) return
    // 至少留一截标题栏在视口里，避免拖丢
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
      className="float-window"
      style={{ left: pos.x, top: pos.y }}
      role="dialog"
      aria-label="用户管理"
    >
      <div
        className="float-head"
        onPointerDown={startDrag}
        onPointerMove={drag}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
      >
        <span>用户管理</span>
        <button type="button" className="modal-close" onClick={onClose} aria-label="关闭用户管理">
          ×
        </button>
      </div>
      <div className="float-body">
        <UsersPanel />
      </div>
    </div>
  )
}
