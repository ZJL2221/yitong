import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { providerLabel } from '../providerLabels'
import type { AvailableModel } from '../types'
import Tip from './Tip'

interface Props {
  /** 模型正在输出：输入框仍可编辑，发送按钮变成停止 */
  sending: boolean
  onSend: (text: string) => void
  onStop: () => void
  /** 选择文件后交给页面去上传 */
  onUpload: (files: FileList) => void
  uploading: boolean
  /** 附件还在解析：此时不允许发送 */
  parsing: boolean
  /** 页面初始化未完成：此时不允许发送 */
  locked: boolean
  webSearch: boolean
  onWebSearchChange: (value: boolean) => void
  /** 只有管理员能切换模型；普通用户不显示模型选择器 */
  showModelPicker: boolean
  /** 可切换的模型：显示当前模型，点击按供应商分组展开 */
  models: AvailableModel[]
  currentModelId: number | null
  onModelChange: (id: number) => void
  /** 当前模型的深度思考设置：只有管理员能改 */
  onThinkingChange: (
    id: number,
    patch: { thinking_enabled?: boolean; thinking_effort?: 'high' | 'max' },
  ) => void
  maxInputTokens: number
  /** 附件胶囊之类的内容，渲染在输入框上方、同一个卡片里 */
  children?: ReactNode
}

/** 与后端一致的粗略 token 估算：中文约 1 字 1 token，其他约 3 字符 1 token。 */
function estimateTokens(text: string): number {
  if (!text) return 0
  let cjk = 0
  for (const char of text) {
    if (char >= '\u4e00' && char <= '\u9fff') cjk += 1
  }
  const other = text.length - cjk
  return Math.max(1, cjk + Math.floor((other + 2) / 3))
}

/** 输入框：Enter 发送，Shift+Enter 换行。输出期间仍可编辑，但不会再提交。 */
export default function Composer({
  sending,
  onSend,
  onStop,
  onUpload,
  uploading,
  parsing,
  locked,
  webSearch,
  onWebSearchChange,
  showModelPicker,
  models,
  currentModelId,
  onModelChange,
  onThinkingChange,
  maxInputTokens,
  children,
}: Props) {
  const [text, setText] = useState('')
  const [expanded, setExpanded] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  const usedTokens = estimateTokens(text)
  const overLimit = maxInputTokens > 0 && usedTokens > maxInputTokens

  function submit() {
    const value = text.trim()
    if (!value || sending || parsing || locked || overLimit) return
    onSend(value)
    setText('')
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      submit()
    }
  }

  return (
    <div className={expanded ? 'composer expanded' : 'composer'}>
      {children}

      <div className="composer-expand-wrap">
        <Tip text={expanded ? '还原输入框' : '放大输入框'}>
          <button
            type="button"
            className="composer-expand"
            aria-label={expanded ? '还原输入框' : '放大输入框'}
            aria-pressed={expanded}
            onClick={() => setExpanded((value) => !value)}
          >
            {expanded ? <CollapseIcon /> : <ExpandIcon />}
          </button>
        </Tip>
      </div>

      <textarea
        className="composer-input"
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder={
          locked
            ? '正在加载会话…'
            : parsing
              ? '附件解析中，稍候再发送'
              : sending
                ? '模型正在回答，可以先写下一条问题'
                : '输入问题，Enter 发送，Shift+Enter 换行'
        }
        rows={1}
      />

      {overLimit && (
        <p className="composer-limit">
          已输入约 {usedTokens} token，超过单条消息上限 {maxInputTokens}，请精简后再发送。
        </p>
      )}

      <div className="composer-bar">
        <div className="composer-tools">
          <Tip text="上传附件">
            <button
              type="button"
              className="composer-icon"
              disabled={uploading}
              onClick={() => fileRef.current?.click()}
            >
              +
            </button>
          </Tip>

          <input
            ref={fileRef}
            type="file"
            hidden
            multiple
            accept=".pdf,.docx,.md,.markdown,.txt"
            onChange={(event) => {
              const files = event.target.files
              if (files && files.length > 0) onUpload(files)
              // 清空，允许连续选择同一个文件
              event.target.value = ''
            }}
          />

          <Tip text="联网搜索（参考官网最新信息）">
            <button
              type="button"
              className={webSearch ? 'composer-web on' : 'composer-web'}
              aria-pressed={webSearch}
              onClick={() => onWebSearchChange(!webSearch)}
            >
              联网搜索
            </button>
          </Tip>
        </div>

        <div className="composer-actions">
          {showModelPicker && (
            <ModelPicker
              models={models}
              currentId={currentModelId}
              onSelect={onModelChange}
              onThinkingChange={onThinkingChange}
              disabled={locked}
            />
          )}

          {sending ? (
            <Tip text="停止生成">
              <button
                type="button"
                className="composer-send stopping"
                onClick={onStop}
                aria-label="停止生成"
              >
                <StopIcon />
              </button>
            </Tip>
          ) : (
            <Tip
              text={
                locked ? '正在加载会话' : parsing ? '附件解析中，请稍候' : '发送（Enter）'
              }
            >
              <button
                type="button"
                className="composer-send"
                onClick={submit}
                disabled={overLimit || parsing || locked || !text.trim()}
              >
                ↑
              </button>
            </Tip>
          )}
        </div>
      </div>
    </div>
  )
}

function ModelPicker({
  models,
  currentId,
  onSelect,
  onThinkingChange,
  disabled,
}: {
  models: AvailableModel[]
  currentId: number | null
  onSelect: (id: number) => void
  onThinkingChange: (
    id: number,
    patch: { thinking_enabled?: boolean; thinking_effort?: 'high' | 'max' },
  ) => void
  disabled: boolean
}) {
  const [open, setOpen] = useState(false)
  /** 悬停当前模型后展开的思考设置面板 */
  const [thinkingId, setThinkingId] = useState<number | null>(null)
  const rootRef = useRef<HTMLDivElement>(null)
  const hoverTimer = useRef<number | null>(null)
  const current = models.find((item) => item.id === currentId) ?? null

  // 点空白处收起
  useEffect(() => {
    if (!open) return
    function handleDown(event: MouseEvent) {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', handleDown)
    return () => document.removeEventListener('mousedown', handleDown)
  }, [open])

  useEffect(() => {
    return () => {
      if (hoverTimer.current !== null) window.clearTimeout(hoverTimer.current)
    }
  }, [])

  function clearHover() {
    if (hoverTimer.current !== null) {
      window.clearTimeout(hoverTimer.current)
      hoverTimer.current = null
    }
    setThinkingId(null)
  }

  function startHover(id: number) {
    // 只有当前选中的模型才展开思考设置
    if (id !== currentId) return
    if (hoverTimer.current !== null) window.clearTimeout(hoverTimer.current)
    hoverTimer.current = window.setTimeout(() => {
      setThinkingId(id)
      hoverTimer.current = null
    }, 450)
  }

  const groups = new Map<string, AvailableModel[]>()
  for (const model of models) {
    const list = groups.get(model.provider) ?? []
    list.push(model)
    groups.set(model.provider, list)
  }

  return (
    <div className="model-picker" ref={rootRef}>
      <Tip text="切换模型">
        <button
          type="button"
          className="model-trigger"
          disabled={disabled}
          aria-haspopup="listbox"
          aria-expanded={open}
          onClick={() => {
            if (open) setThinkingId(null)
            setOpen(!open)
          }}
        >
          <span className="model-trigger-name">{current?.model_name ?? '选择模型'}</span>
          <span className="model-trigger-arrow">{open ? '▴' : '▾'}</span>
        </button>
      </Tip>

      {open && (
        <div className="model-menu" role="listbox" aria-label="选择模型">
          {models.length === 0 && (
            <p className="model-menu-empty">管理员还没有添加可用模型。</p>
          )}

          {[...groups.entries()].map(([provider, items]) => (
            <div key={provider} className="model-group">
              <div className="model-group-label">{providerLabel(provider)}</div>
              {items.map((model) => (
                <div
                  key={model.id}
                  className="model-option-wrap"
                  onMouseEnter={() => startHover(model.id)}
                  onMouseLeave={clearHover}
                >
                  <button
                    type="button"
                    role="option"
                    aria-selected={model.id === currentId}
                    className={model.id === currentId ? 'model-option on' : 'model-option'}
                    onClick={() => {
                      onSelect(model.id)
                      setThinkingId(null)
                      setOpen(false)
                    }}
                  >
                    <span className="model-option-name">{model.model_name}</span>
                    <span className="model-option-meta">
                      {model.thinking_enabled && <span className="model-think-badge">思考</span>}
                      {model.id === currentId && <span className="model-option-check">✓</span>}
                    </span>
                  </button>

                  {thinkingId === model.id && (
                    <div className="model-thinking">
                      <div className="model-thinking-row">
                        <span>深度思考</span>
                        <button
                          type="button"
                          role="switch"
                          aria-checked={model.thinking_enabled}
                          className={
                            model.thinking_enabled ? 'model-switch on' : 'model-switch'
                          }
                          onClick={() =>
                            onThinkingChange(model.id, {
                              thinking_enabled: !model.thinking_enabled,
                            })
                          }
                        >
                          <span className="knob" />
                        </button>
                      </div>

                      {model.thinking_enabled && (
                        <label className="model-thinking-level">
                          <span>思考等级</span>
                          <input
                            type="range"
                            min={0}
                            max={1}
                            step={1}
                            value={model.thinking_effort === 'max' ? 1 : 0}
                            onChange={(event) =>
                              onThinkingChange(model.id, {
                                thinking_effort:
                                  Number(event.target.value) === 1 ? 'max' : 'high',
                              })
                            }
                          />
                          <b>{model.thinking_effort === 'max' ? '最高' : '标准'}</b>
                        </label>
                      )}

                      <p className="model-thinking-hint">
                        仅对支持深度思考的模型有效；开启后首字延迟和输出 token 会增加。
                      </p>
                    </div>
                  )}
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function StopIcon() {
  return (
    <svg viewBox="0 0 12 12" width="13" height="13" aria-hidden="true">
      <rect x="1" y="1" width="10" height="10" rx="2.5" fill="currentColor" />
    </svg>
  )
}

function ExpandIcon() {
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
      <path d="M15 3h6v6" />
      <path d="M9 21H3v-6" />
      <path d="M21 3l-7 7" />
      <path d="M3 21l7-7" />
    </svg>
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
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M4 14h6v6" />
      <path d="M20 10h-6V4" />
      <path d="M14 10l7-7" />
      <path d="M3 21l7-7" />
    </svg>
  )
}

