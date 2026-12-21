import { useEffect, useRef, useState } from 'react'

/** 悬停 400ms 后显示的小气泡提示。 */
export default function Tip({
  text,
  children,
}: {
  text: string
  children: React.ReactNode
}) {
  const [show, setShow] = useState(false)
  const timer = useRef<number | null>(null)

  useEffect(() => {
    return () => {
      if (timer.current !== null) window.clearTimeout(timer.current)
    }
  }, [])

  function open() {
    if (timer.current !== null) window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setShow(true), 400)
  }

  function close() {
    if (timer.current !== null) window.clearTimeout(timer.current)
    timer.current = null
    setShow(false)
  }

  return (
    <span
      className="tip-wrap"
      onMouseEnter={open}
      onMouseLeave={close}
      onFocus={open}
      onBlur={close}
      onClick={close}
    >
      {children}
      {show && (
        <span className="tip-bubble" role="tooltip">
          {text}
          <span className="tip-arrow" />
        </span>
      )}
    </span>
  )
}
