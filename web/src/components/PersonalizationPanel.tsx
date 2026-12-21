import { useEffect, useState } from 'react'
import { ApiError, api } from '../api/client'
import type { AgentSettings } from '../types'
import './personalization.css'

type Field = 'system_prompt' | 'long_term_memory'

const FIELDS: Record<Field, { title: string; desc: string; placeholder: string }> = {
  system_prompt: {
    title: '系统提示词',
    desc: '定义易通的身份、回答范围与语气，所有用户共用。',
    placeholder: '例如：你是易通，重庆移通学院的校园助手……',
  },
  long_term_memory: {
    title: '长期记忆',
    desc: '跨会话保存的重要信息与结论，每次会话都会放入上下文。',
    placeholder: '例如：学校官网域名、常用部门电话、回答偏好……',
  },
}

export default function PersonalizationPanel() {
  const [settings, setSettings] = useState<AgentSettings | null>(null)
  const [editing, setEditing] = useState<Field | null>(null)
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState('')
  const [msgOk, setMsgOk] = useState(false)

  useEffect(() => {
    api
      .getAgentSettings()
      .then(setSettings)
      .catch((e) => {
        setMsgOk(false)
        setMsg(e instanceof ApiError ? e.message : '读取失败')
      })
  }, [])

  if (!settings) return <p className="panel-hint">正在加载…</p>

  async function save(field: Field, value: string) {
    if (!settings) return

    setSaving(true)
    setMsg('')
    const patch: Partial<AgentSettings> =
      field === 'system_prompt' ? { system_prompt: value } : { long_term_memory: value }

    try {
      setSettings(await api.updateAgentSettings(patch))
      setEditing(null)
      setMsgOk(true)
      setMsg('已保存，下一次对话生效')
    } catch (e) {
      setMsgOk(false)
      setMsg(e instanceof ApiError ? e.message : '保存失败')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div>
      <h3 className="panel-title">个性化</h3>

      {(Object.keys(FIELDS) as Field[]).map((field) => (
        <section className="pref-card" key={field}>
          <div className="pref-head">
            <div className="pref-text">
              <h4 className="pref-title">{FIELDS[field].title}</h4>
              <p className="pref-desc">{FIELDS[field].desc}</p>
            </div>
            <button type="button" className="pref-edit" onClick={() => setEditing(field)}>
              编辑
            </button>
          </div>
          <div className="pref-box">{settings[field] || '（暂无内容）'}</div>
        </section>
      ))}

      {msg ? (
        <p className={msgOk ? 'panel-ok' : 'panel-error'}>{msg}</p>
      ) : (
        <p className="panel-hint">修改后保存，下一次对话生效。</p>
      )}

      {editing && (
        <EditorDialog
          title={FIELDS[editing].title}
          placeholder={FIELDS[editing].placeholder}
          value={settings[editing]}
          saving={saving}
          onClose={() => setEditing(null)}
          onSave={(text) => save(editing, text)}
        />
      )}
    </div>
  )
}

function EditorDialog({
  title,
  value,
  placeholder,
  saving,
  onClose,
  onSave,
}: {
  title: string
  value: string
  placeholder: string
  saving: boolean
  onClose: () => void
  onSave: (text: string) => void
}) {
  const [draft, setDraft] = useState(value)

  return (
    <div className="dialog-mask">
      <div className="dialog editor-dialog">
        <div className="dialog-head">
          <span>{title}</span>
          <button type="button" className="dialog-close" onClick={onClose}>
            ×
          </button>
        </div>

        <div className="dialog-body editor-body">
          <textarea
            className="editor-textarea"
            value={draft}
            placeholder={placeholder}
            autoFocus
            onChange={(e) => setDraft(e.target.value)}
          />
        </div>

        <div className="dialog-foot editor-foot">
          <div className="foot-btns">
            <button type="button" className="ghost-btn" onClick={onClose}>
              取消
            </button>
            <button type="button" className="primary-btn" disabled={saving} onClick={() => onSave(draft)}>
              {saving ? '保存中…' : '保存'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
