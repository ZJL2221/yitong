import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { Message, Source } from '../types'
import Tip from './Tip'

interface Props {
  messages: Message[]
  sending: boolean
  /** 重试这条回答：页面负责删除这一轮并重新提问 */
  onRetry?: (message: Message) => void
  /** 删除用户的这条提问，连同对应回答 */
  onDeleteExchange?: (message: Message) => void
  /** 外层传入的滚动容器引用：发送消息后由页面负责滚到最新一条 */
  scrollRef?: React.RefObject<HTMLDivElement | null>
  /** 滚动时通知页面，用于「回到最新」按钮和右侧提问导航 */
  onScroll?: () => void
  /** 正在流式输出的助手消息 id；这条消息输出完成前不显示操作行 */
  streamingId?: number | null
}

/** 消息区：用户靠右，助手靠左，底部带操作行。 */
export default function MessageList({
  messages,
  sending,
  onRetry,
  onDeleteExchange,
  scrollRef,
  onScroll,
  streamingId,
}: Props) {
  /** 正在查看详情的来源 */
  const [detail, setDetail] = useState<{ source: Source; index: number } | null>(null)

  if (messages.length === 0 && !sending) {
    return (
      <div className="messages empty" ref={scrollRef}>
        <img className="empty-logo" src="/logo.png" alt="易通 Logo" />
        <p className="empty-name">易通</p>
        <p>你好，我是易通。可以问校历、报到流程、校园生活。</p>
      </div>
    )
  }

  /** 点正文里的 [n]：展开来源区，并把对应来源闪一下 */
  function handleBubbleClick(event: React.MouseEvent<HTMLDivElement>) {
    const target = (event.target as HTMLElement).closest<HTMLElement>('[data-cite]')
    if (!target) return

    const bubble = event.currentTarget
    const index = target.dataset.cite
    const details = bubble.querySelector<HTMLDetailsElement>('details.sources')
    if (details) details.open = true

    const row = bubble.querySelector<HTMLElement>(`[data-source-index="${index}"]`)
    if (!row) return
    row.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    row.classList.remove('flash')
    void row.offsetWidth // 连续点击同一来源时也能重新触发高亮
    row.classList.add('flash')
    window.setTimeout(() => row.classList.remove('flash'), 1400)
  }

  return (
    <div className="messages" ref={scrollRef} onScroll={onScroll}>
      {messages.map((m) => (
        <div
          key={m.id}
          className={m.role === 'user' ? 'bubble user' : 'bubble ai'}
          data-role={m.role}
          onClick={m.role === 'assistant' ? handleBubbleClick : undefined}
        >
          {m.role === 'assistant' && (
            <div className="msg-author">
              <img className="msg-avatar" src="/logo.png" alt="易通 Logo" />
              <span className="msg-author-name">易通</span>
            </div>
          )}

          {m.role === 'assistant' ? (
            m.content ? (
              <div className="bubble-text markdown">
                <ReactMarkdown
                  remarkPlugins={[remarkGfm, remarkCitations]}
                  components={{
                    a: ({ node: _node, href, children, ...props }) => {
                      // #cite-n 是正文里的 [n] 角标，不是外链
                      if (href?.startsWith('#cite-')) {
                        return (
                          <button type="button" className="cite-ref" data-cite={href.slice(6)}>
                            {children}
                          </button>
                        )
                      }
                      return (
                        <a {...props} href={href} target="_blank" rel="noreferrer">
                          {children}
                        </a>
                      )
                    },
                  }}
                >
                  {m.content}
                </ReactMarkdown>
              </div>
            ) : (
              <div className="bubble-text typing">
                {sending ? '正在思考…' : '没有返回内容'}
              </div>
            )
          ) : (
            <>
              <div className="bubble-text">{m.content}</div>
              {m.attachments.length > 0 && (
                <div className="message-attachments">
                  {m.attachments.map((att) => (
                    <span className="message-attachment" key={att.id}>
                      {att.filename}
                    </span>
                  ))}
                </div>
              )}
            </>
          )}

          {m.role === 'assistant' && (
            <SourceList sources={m.sources} content={m.content} onOpen={setDetail} />
          )}

          {m.role === 'assistant' && m.id !== streamingId && (
            <div className="bubble-actions">
              <Tip text="复制文本">
                <button
                  type="button"
                  aria-label="复制文本"
                  onClick={() => navigator.clipboard.writeText(m.content)}
                >
                  <CopyIcon />
                </button>
              </Tip>
              {onRetry && (
                <Tip text="重试">
                  <button type="button" aria-label="重试" onClick={() => onRetry(m)}>
                    <RetryIcon />
                  </button>
                </Tip>
              )}
              <span className="action-divider" aria-hidden="true" />
              <span>{formatTime(m.created_at)}</span>
              <span className="action-divider" aria-hidden="true" />
              <span>内容由 AI 生成</span>
            </div>
          )}

          {m.role === 'user' && (
            <div className="bubble-actions">
              <Tip text="复制文本">
                <button
                  type="button"
                  aria-label="复制文本"
                  onClick={() => navigator.clipboard.writeText(m.content)}
                >
                  <CopyIcon />
                </button>
              </Tip>
              {onDeleteExchange && !sending && (
                <Tip text="删除">
                  <button
                    type="button"
                    className="danger"
                    aria-label="删除"
                    onClick={() => onDeleteExchange(m)}
                  >
                    <TrashIcon />
                  </button>
                </Tip>
              )}
            </div>
          )}
        </div>
      ))}

      {detail && <SourceDialog item={detail} onClose={() => setDetail(null)} />}
    </div>
  )
}

/** 匹配回答里的 [1]、[1][2]、[1,2]、[1-3]，也兼容中文括号。 */
const CITATION = /(?:\[|【)\s*(\d+(?:\s*[,，、\-–]\s*\d+)*)\s*(?:\]|】)/g

/** 消息时间精确到分钟，按浏览器本地时区显示。 */
function formatTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (num: number) => String(num).padStart(2, '0')
  return `${date.getFullYear()}年${date.getMonth() + 1}月${date.getDate()}日 ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function CopyIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="14"
      height="14"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <rect x="9" y="9" width="11" height="11" rx="2" />
      <path d="M5 15V5a2 2 0 0 1 2-2h10" />
    </svg>
  )
}

function RetryIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="14"
      height="14"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M21 12a9 9 0 1 1-3.2-6.9" />
      <path d="M21 4v5h-5" />
    </svg>
  )
}

function TrashIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="14"
      height="14"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M4 7h16" />
      <path d="M10 11v6" />
      <path d="M14 11v6" />
      <path d="M6 7l1 13h10l1-13" />
      <path d="M9 7V4h6v3" />
    </svg>
  )
}

function collectCitations(content: string): Set<number> {
  const cited = new Set<number>()

  for (const match of content.matchAll(CITATION)) {
    for (const part of match[1].split(/[,，、]/)) {
      const [start, end] = part.split(/[-–]/).map((value) => Number(value.trim()))
      if (!Number.isInteger(start)) continue

      if (end === undefined) {
        cited.add(start)
      } else if (Number.isInteger(end) && end >= start) {
        for (let index = start; index <= end; index += 1) cited.add(index)
      }
    }
  }

  return cited
}

/* ---------- 引用角标：把正文里的 [n] 变成可点击 ---------- */

type MdNode = {
  type: string
  value?: string
  url?: string
  children?: MdNode[]
}

/** 代码块和已有链接里不再插入角标 */
const NO_CITE_PARENTS = new Set(['code', 'inlineCode', 'link'])

/** 纯文本按 [n] 切开，引用部分变成 citation:n 链接，交给 components.a 渲染成按钮 */
function splitCitations(text: string): MdNode[] {
  const nodes: MdNode[] = []
  let last = 0

  for (const match of text.matchAll(CITATION)) {
    const start = match.index ?? 0
    if (start > last) nodes.push({ type: 'text', value: text.slice(last, start) })

    const first = Number(match[1].split(/[,，、\-–]/)[0].trim())
    nodes.push({
      type: 'link',
      // 用 # 开头的相对地址，react-markdown 默认的 URL 过滤不会把它删掉
      url: `#cite-${Number.isInteger(first) ? first : 0}`,
      children: [{ type: 'text', value: match[0] }],
    })
    last = start + match[0].length
  }

  if (nodes.length === 0) return [{ type: 'text', value: text }]
  if (last < text.length) nodes.push({ type: 'text', value: text.slice(last) })
  return nodes
}

function walkCitations(node: MdNode) {
  if (!node.children) return

  const next: MdNode[] = []
  for (const child of node.children) {
    if (child.type === 'text' && child.value) {
      next.push(...splitCitations(child.value))
      continue
    }
    if (!NO_CITE_PARENTS.has(child.type)) walkCitations(child)
    next.push(child)
  }
  node.children = next
}

/** remark 插件：从句法树层面替换，避免在渲染后用 DOM 再改一遍 */
function remarkCitations() {
  return (tree: MdNode) => {
    walkCitations(tree)
  }
}

/* ---------- 参考来源 ---------- */

/**
 * 参考来源：默认折叠，按「知识库 / 联网」分组。
 * 只列出回答真正引用到的 [n]；联网分组另外注明「搜到几条、引用几条」，
 * 这样既不会把模型没用上的网页塞给用户，也能看出联网确实执行过。
 */
function SourceList({
  sources,
  content,
  onOpen,
}: {
  sources: Source[]
  content: string
  onOpen: (item: { source: Source; index: number }) => void
}) {
  const cited = collectCitations(content)
  const indexed = sources.map((source, index) => ({ source, index: index + 1 }))
  const local = indexed.filter((item) => item.source.type === 'local' && cited.has(item.index))
  const webAll = indexed.filter((item) => item.source.type === 'web')
  const web = webAll.filter((item) => cited.has(item.index))
  const shown = local.length + web.length

  if (shown === 0 && webAll.length === 0) return null

  return (
    <details className="sources">
      <summary>{shown > 0 ? `参考来源（${shown}）` : '参考来源'}</summary>
      <div className="sources-body">
        {local.length > 0 && (
          <div className="source-group">
            <div className="source-group-title">知识库</div>
            {local.map(({ source, index }) => (
              <button
                type="button"
                className="source-item"
                key={`local-${index}`}
                data-source-index={index}
                onClick={() => onOpen({ source, index })}
              >
                <span className="source-index">[{index}]</span>
                <span className="source-local" title={source.snippet ?? ''}>
                  {source.title}
                </span>
              </button>
            ))}
          </div>
        )}

        {webAll.length > 0 && (
          <div className="source-group">
            <div className="source-group-title">
              联网（搜到 {webAll.length} 条，引用 {web.length} 条）
            </div>
            {web.map(({ source, index }) => (
              <button
                type="button"
                className="source-item"
                key={`web-${index}`}
                data-source-index={index}
                onClick={() => onOpen({ source, index })}
              >
                <span className="source-index">[{index}]</span>
                <span className="source-local" title={source.snippet ?? ''}>
                  {source.title}
                </span>
              </button>
            ))}
          </div>
        )}
      </div>
    </details>
  )
}

/** 来源详情弹窗：标题、链接、片段。 */
function SourceDialog({
  item,
  onClose,
}: {
  item: { source: Source; index: number }
  onClose: () => void
}) {
  const { source, index } = item
  const isWeb = source.type === 'web'

  return (
    <div className="source-mask" role="dialog" aria-modal="true" onClick={onClose}>
      <div className="source-dialog" onClick={(event) => event.stopPropagation()}>
        <div className="source-dialog-head">
          <span>
            [{index}] {isWeb ? '联网来源' : '知识库来源'}
          </span>
          <button type="button" className="source-dialog-close" onClick={onClose} aria-label="关闭">
            ×
          </button>
        </div>

        <h4 className="source-dialog-title">{source.title}</h4>

        {isWeb && source.url && (
          <a className="source-dialog-link" href={source.url} target="_blank" rel="noreferrer">
            {source.url}
          </a>
        )}

        {isWeb ? (
          <p className="source-dialog-body">
            {source.snippet || '这条来源没有保存摘要。'}
          </p>
        ) : (
          <p className="source-dialog-body">
            {source.before}
            <span className="source-hit">{source.snippet || '这条来源没有保存摘要。'}</span>
            {source.after}
          </p>
        )}

        {typeof source.score === 'number' && (
          <p className="source-dialog-meta">相关度：{source.score.toFixed(3)}</p>
        )}

        {!isWeb && (
          <p className="source-dialog-meta">
            片段来自文档切片，完整内容请到「文档管理」查看原文件。
          </p>
        )}
      </div>
    </div>
  )
}
