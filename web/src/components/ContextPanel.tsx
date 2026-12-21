import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { ContextSettings } from '../types'

/** 上下文管理：预算分配、检索/工具和思考模式。 */
export default function ContextPanel() {
  const [settings, setSettings] = useState<ContextSettings | null>(null)
  const [msg, setMsg] = useState('')
  const [msgOk, setMsgOk] = useState(false)

  useEffect(() => {
    api
      .getContextSettings()
      .then(setSettings)
      .catch(() => {
        setMsgOk(false)
        setMsg('读取失败')
      })
  }, [])

  async function update(patch: Partial<ContextSettings>) {
    if (!settings) return
    setSettings({ ...settings, ...patch })
    setMsg('')
    try {
      await api.updateContextSettings(patch)
      setMsgOk(true)
      setMsg('已保存，下一次对话生效')
    } catch {
      setMsgOk(false)
      setMsg('保存失败')
    }
  }

  if (!settings) return <p className="panel-hint">正在加载…</p>

  return (
    <div>
      <h3 className="panel-title">上下文管理</h3>

      <h4 className="sub-title">预算分配</h4>

      <div className="form-row">
        <label className="form-label" htmlFor="ctx-max-context">
          送入模型的最大上下文 token 数
        </label>
        <input
          id="ctx-max-context"
          type="number"
          min={4000}
          max={128000}
          value={settings.max_context_tokens}
          onChange={(e) =>
            setSettings({ ...settings, max_context_tokens: Number(e.target.value) })
          }
          onBlur={() => update({ max_context_tokens: settings.max_context_tokens })}
        />
        <span className="form-hint">
          优先级：系统提示 → 长期记忆 → 当前问题 + 本轮附件 → 检索资料 → 历史消息。
          超出时从历史开始裁，其次检索资料和附件。
        </span>
      </div>

      <div className="form-row">
        <label className="form-label" htmlFor="ctx-max-input">
          单条消息最大 token 数
        </label>
        <input
          id="ctx-max-input"
          type="number"
          min={100}
          max={32000}
          value={settings.max_input_tokens}
          onChange={(e) =>
            setSettings({ ...settings, max_input_tokens: Number(e.target.value) })
          }
          onBlur={() => update({ max_input_tokens: settings.max_input_tokens })}
        />
        <span className="form-hint">
          只限制你输入的问题文字，不含附件；超过时直接拒绝，不调模型。
        </span>
      </div>

      <div className="form-row">
        <label className="form-label" htmlFor="ctx-attachment">
          本轮附件最大 token 数
        </label>
        <input
          id="ctx-attachment"
          type="number"
          min={500}
          max={32000}
          value={settings.attachment_tokens}
          onChange={(e) =>
            setSettings({ ...settings, attachment_tokens: Number(e.target.value) })
          }
          onBlur={() => update({ attachment_tokens: settings.attachment_tokens })}
        />
        <span className="form-hint">
          只算本轮待发送附件，多个附件共享；发送后附件进入历史消息，不再占本轮额度。
        </span>
      </div>

      <div className="form-row">
        <label className="form-label" htmlFor="ctx-retrieval">
          检索资料最大 token 数
        </label>
        <input
          id="ctx-retrieval"
          type="number"
          min={0}
          max={20000}
          value={settings.retrieval_tokens}
          onChange={(e) =>
            setSettings({ ...settings, retrieval_tokens: Number(e.target.value) })
          }
          onBlur={() => update({ retrieval_tokens: settings.retrieval_tokens })}
        />
        <span className="form-hint">
          工具检索结果的上限；系统会先为它预留预算，再计算历史消息。
        </span>
      </div>

      <div className="form-row">
        <label className="form-label" htmlFor="ctx-long-term">
          长期记忆最大 token 数
        </label>
        <input
          id="ctx-long-term"
          type="number"
          min={0}
          max={8000}
          value={settings.long_term_memory_tokens}
          onChange={(e) =>
            setSettings({ ...settings, long_term_memory_tokens: Number(e.target.value) })
          }
          onBlur={() =>
            update({ long_term_memory_tokens: settings.long_term_memory_tokens })
          }
        />
        <span className="form-hint">长期记忆只截断自身，不会挤掉当前问题。</span>
      </div>

      <div className="form-row">
        <label className="form-label" htmlFor="ctx-max-history">
          历史消息最大 token 数
        </label>
        <input
          id="ctx-max-history"
          type="number"
          min={0}
          max={64000}
          value={settings.max_history_tokens}
          onChange={(e) =>
            setSettings({ ...settings, max_history_tokens: Number(e.target.value) })
          }
          onBlur={() => update({ max_history_tokens: settings.max_history_tokens })}
        />
        <span className="form-hint">
          包含历史提问、回答和已发送附件；0 表示关闭多轮记忆。
        </span>
      </div>

      <div className="form-row">
        <label className="form-label" htmlFor="ctx-max-output">
          最大输出 token 数
        </label>
        <input
          id="ctx-max-output"
          type="number"
          min={64}
          max={16384}
          value={settings.max_output_tokens}
          onChange={(e) =>
            setSettings({ ...settings, max_output_tokens: Number(e.target.value) })
          }
          onBlur={() => update({ max_output_tokens: settings.max_output_tokens })}
        />
        <span className="form-hint">
          本地 Ollama 用 num_predict，云端接口用 max_tokens；这里只控制我们发送和预留的量，
          模型自身的窗口由模型服务决定。
        </span>
      </div>

      <h4 className="sub-title">工具</h4>

      <div className="form-row">
        <label className="form-label" htmlFor="ctx-tool-rounds">
          工具最大轮数
        </label>
        <input
          id="ctx-tool-rounds"
          type="number"
          min={1}
          max={10}
          value={settings.tool_max_rounds}
          onChange={(e) =>
            setSettings({ ...settings, tool_max_rounds: Number(e.target.value) })
          }
          onBlur={() => update({ tool_max_rounds: settings.tool_max_rounds })}
        />
        <span className="form-hint">模型最多连续调用几轮检索，防止工具循环拖慢。</span>
      </div>

      {msg && <p className={msgOk ? 'panel-ok' : 'panel-error'}>{msg}</p>}
    </div>
  )
}
