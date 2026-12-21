import { useEffect, useMemo, useState } from 'react'
import { ApiError, api } from '../api/client'
import { providerLabel } from '../providerLabels'
import type { CatalogModel } from '../types'
import './settings.css'

/** 预设供应商：provider 值、展示名、默认端点、是否需要 Key */
const PROVIDERS: Record<
  string,
  { label: string; baseUrl: string | null; needKey: boolean; icon: string }
> = {
  ollama: { label: 'Ollama', baseUrl: null, needKey: false, icon: '/providers/ollama.svg' },
  openai: {
    label: 'OpenAI',
    baseUrl: 'https://api.openai.com/v1',
    needKey: true,
    icon: '/providers/openai.svg',
  },
  deepseek: {
    label: 'DeepSeek',
    baseUrl: 'https://api.deepseek.com/v1',
    needKey: true,
    icon: '/providers/deepseek.svg',
  },
  qwen: {
    label: '通义千问',
    baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    needKey: true,
    icon: '/providers/qwen.svg',
  },
  zhipu: {
    label: '智谱',
    baseUrl: 'https://open.bigmodel.cn/api/paas/v4',
    needKey: true,
    icon: '/providers/zhipu.svg',
  },
  kimi: {
    label: 'Kimi',
    baseUrl: 'https://api.moonshot.cn/v1',
    needKey: true,
    icon: '/providers/kimi.svg',
  },
}

/** 添加弹窗的两种入口：新供应商 / 已有供应商再加模型 */
type AddTarget =
  | { mode: 'new'; preset: string }
  | {
      mode: 'existing'
      providerId: number
      preset: string
      baseUrl: string | null
      existingNames: string[]
    }

interface ProviderGroup {
  providerId: number
  preset: string
  name: string
  baseUrl: string | null
  models: CatalogModel[]
}

function hostOf(url: string | null): string {
  if (!url) return ''
  try {
    return new URL(url).host
  } catch {
    return url
  }
}

export default function ModelsPanel() {
  const [models, setModels] = useState<CatalogModel[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  /** 打开哪个供应商的管理弹窗（存 provider_id） */
  const [detailId, setDetailId] = useState<number | null>(null)
  /** 打开添加弹窗 */
  const [addTarget, setAddTarget] = useState<AddTarget | null>(null)
  /** 正在编辑的已添加模型 */
  const [editing, setEditing] = useState<CatalogModel | null>(null)

  async function reload() {
    try {
      setModels(await api.listCatalog())
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '加载失败')
    }
  }

  useEffect(() => {
    // 首屏加载：setState 发生在 await 之后，不会造成同步级联渲染
    let active = true
    async function load() {
      try {
        const list = await api.listCatalog()
        if (active) setModels(list)
      } catch (e) {
        if (active) setError(e instanceof ApiError ? e.message : '加载失败')
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [])

  /** 按供应商聚合：一个供应商一行，下挂若干模型 */
  const grouped = useMemo<ProviderGroup[]>(() => {
    const map = new Map<number, ProviderGroup>()
    for (const m of models) {
      const entry = map.get(m.provider_id) ?? {
        providerId: m.provider_id,
        preset: m.provider,
        name: m.provider_name,
        baseUrl: m.base_url,
        models: [],
      }
      entry.models.push(m)
      map.set(m.provider_id, entry)
    }
    return Array.from(map.values())
  }, [models])

  async function run(action: () => Promise<unknown>) {
    setBusy(true)
    setError('')
    try {
      await action()
      await reload()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '操作失败')
    } finally {
      setBusy(false)
    }
  }

  /** 删除整个供应商（连同其下模型）；用的不是 window 之外的组件状态，放在页面上更好找 */
  function handleDeleteProvider(group: ProviderGroup) {
    const used = group.models.some((m) => m.is_default)
    const suffix = used ? '，其中包含当前使用模型' : ''
    if (
      !window.confirm(
        `删除供应商「${providerLabel(group.preset)}」及其 ${group.models.length} 个模型${suffix}？`,
      )
    ) {
      return
    }
    if (detailId === group.providerId) setDetailId(null)
    void run(() => api.deleteProvider(group.providerId))
  }

  const detail = grouped.find((item) => item.providerId === detailId) ?? null
  const defaultModel = models.find((m) => m.is_default) ?? null
  const activeModel = defaultModel

  return (
    <div>
      <div className="panel-head">
        <h3 className="panel-title">模型管理</h3>
        <div className="panel-actions">
          <button
            type="button"
            className="primary-btn"
            onClick={() => setAddTarget({ mode: 'new', preset: 'custom' })}
          >
            自定义供应商
          </button>
        </div>
      </div>

      <div className={activeModel ? 'current-model' : 'current-model warn'}>
        <span className="current-label">当前使用模型</span>
        {activeModel ? (
          <>
            <b>{activeModel.model_name}</b>
            <span className="current-meta">
              {providerLabel(activeModel.provider)} · {activeModel.model_name}
            </span>
          </>
        ) : (
          <span>尚未设置当前模型，在供应商里点模型右侧的「使用」</span>
        )}
      </div>

      {error && <div className="panel-error">{error}</div>}

      <h4 className="sub-title">已添加的供应商</h4>
      <div className="provider-list">
        {grouped.length === 0 && <p className="panel-hint">还没有供应商。下面选一个添加。</p>}

        {grouped.map((group) => {
          const hasDefault = group.models.some((m) => m.is_default)
          const customHost = hostOf(group.baseUrl)
          const presetIcon = PROVIDERS[group.preset]?.icon

          return (
            <div key={group.providerId} className="provider-item added provider-row">
              <button
                type="button"
                className="provider-main"
                onClick={() => setDetailId(group.providerId)}
              >
                <span className="provider-icon">
                  {presetIcon ? <img src={presetIcon} alt="" /> : '·'}
                </span>
                <span className="provider-label">{providerLabel(group.preset)}</span>
                <span className="provider-desc">
                  {group.models.length} 个模型{customHost ? ` · ${customHost}` : ''}
                </span>
                {hasDefault && <span className="badge">使用中</span>}
                <span className="provider-arrow">›</span>
              </button>
              <button
                type="button"
                className="provider-delete"
                title="删除供应商"
                aria-label={`删除供应商 ${providerLabel(group.preset)}`}
                disabled={busy}
                onClick={() => handleDeleteProvider(group)}
              >
                删除
              </button>
            </div>
          )
        })}
      </div>

      <h4 className="sub-title">添加提供商</h4>
      <div className="provider-list">
        {Object.entries(PROVIDERS).map(([key, p]) => {
          const existing = grouped.find((item) => item.preset === key)
          return (
            <button
              key={key}
              type="button"
              className="provider-item"
              onClick={() => {
                // 已添加的供应商不再走「新建」，直接打开管理，避免重复录入密钥
                if (existing) setDetailId(existing.providerId)
                else setAddTarget({ mode: 'new', preset: key })
              }}
            >
              <span className="provider-icon">
                <img src={p.icon} alt="" />
              </span>
              <span className="provider-label">{p.label}</span>
              <span className="provider-desc">
                {existing ? '已添加，点击管理' : p.needKey ? 'OpenAI 兼容接口' : '本地运行，无需 Key'}
              </span>
              {existing && <span className="badge">已添加</span>}
              <span className="provider-arrow">›</span>
            </button>
          )
        })}
      </div>

      {detail && (
        <ProviderDetail
          provider={detail}
          busy={busy}
          onClose={() => setDetailId(null)}
          onRun={run}
          onEditModel={setEditing}
          onAddModel={() =>
            setAddTarget({
              mode: 'existing',
              providerId: detail.providerId,
              preset: detail.preset,
              baseUrl: detail.baseUrl,
              existingNames: detail.models.map((m) => m.model_name),
            })
          }
        />
      )}

      {addTarget && (
        <ProviderDialog
          target={addTarget}
          onClose={() => setAddTarget(null)}
          onChanged={() => reload()}
          onSaved={() => {
            setAddTarget(null)
            reload()
          }}
        />
      )}

      {editing && (
        <EditModelDialog
          model={editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null)
            reload()
          }}
        />
      )}
    </div>
  )
}

/* ---------- 供应商详情：在这里改模型 ---------- */

function ProviderDetail({
  provider,
  busy,
  onClose,
  onRun,
  onEditModel,
  onAddModel,
}: {
  provider: ProviderGroup
  busy: boolean
  onClose: () => void
  onRun: (action: () => Promise<unknown>) => Promise<void>
  onEditModel: (model: CatalogModel) => void
  onAddModel: () => void
}) {
  return (
    <div className="dialog-mask">
      <div className="dialog">
        <div className="dialog-head">
          <span>{providerLabel(provider.preset)}</span>
          <button type="button" className="dialog-close" onClick={onClose}>
            ×
          </button>
        </div>

        <div className="dialog-body">
          <div className="panel-head">
            <h4 className="sub-title" style={{ margin: 0 }}>
              该供应商下的模型
            </h4>
            <button type="button" className="primary-btn" onClick={onAddModel}>
              ＋ 添加模型
            </button>
          </div>

          <div className="model-list">
            {provider.models.length === 0 && <p className="panel-hint">还没有模型，点右上角添加。</p>}

            {provider.models.map((m) => (
              <div key={m.id} className={m.is_default ? 'model-row default' : 'model-row'}>
                <div className="model-info">
                  <span className="model-name">{m.model_name}</span>
                  {m.temperature !== null && (
                    <span className="model-meta">T={m.temperature}</span>
                  )}
                </div>
                <div className="model-actions">
                  <button type="button" disabled={busy} onClick={() => onEditModel(m)}>
                    编辑
                  </button>
                  {m.is_default ? (
                    <span className="badge">使用中</span>
                  ) : (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        onRun(() => api.updateCatalogModel(m.id, { is_default: true }))
                      }
                    >
                      使用
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      if (!window.confirm(`删除模型「${m.model_name}」？`)) return
                      onRun(() => api.deleteCatalogModel(m.id))
                    }}
                  >
                    删除
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="dialog-foot">
          <span className="foot-hint">供应商的密钥会保留，下次添加同地址的模型可直接复用。</span>
          <div className="foot-btns">
            <button type="button" className="ghost-btn" onClick={onClose}>
              完成
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

/* ---------- 添加弹窗 ---------- */

function ProviderDialog({
  target,
  onClose,
  onChanged,
  onSaved,
}: {
  target: AddTarget
  onClose: () => void
  /** 目录内容变了但不关闭弹窗（例如同步 Ollama 后刷新列表） */
  onChanged: () => Promise<void>
  onSaved: () => void
}) {
  const [preset] = useState(target.preset)
  // 已有供应商直接带上 id；新供应商首次添加成功后也会拿到 id，后续复用密钥
  const [providerId, setProviderId] = useState<number | null>(
    target.mode === 'existing' ? target.providerId : null,
  )
  const [baseUrl, setBaseUrl] = useState(
    target.mode === 'new' ? (PROVIDERS[target.preset]?.baseUrl ?? '') : '',
  )
  const [apiKey, setApiKey] = useState('')
  const [modelId, setModelId] = useState('')
  const [temperature, setTemperature] = useState('')
  const [thinkingEnabled, setThinkingEnabled] = useState(false)
  const [thinkingEffort, setThinkingEffort] = useState<'high' | 'max'>('high')
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [showKey, setShowKey] = useState(false)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<{ ok: boolean; text: string } | null>(null)

  /** Ollama 批量同步：结果只在本窗口提示，不关闭弹窗 */
  const [syncing, setSyncing] = useState(false)
  const [syncMsg, setSyncMsg] = useState('')

  /** 从上游发现的模型列表 */
  const [upstream, setUpstream] = useState<string[] | null>(null)
  const [upstreamOpen, setUpstreamOpen] = useState(false)
  const [upstreamMsg, setUpstreamMsg] = useState('')
  const [fetching, setFetching] = useState(false)
  const [adding, setAdding] = useState('')
  const [added, setAdded] = useState<string[]>(
    target.mode === 'existing' ? target.existingNames : [],
  )

  const [ollamaModels, setOllamaModels] = useState<string[]>([])
  /** 后端当前实际连的 Ollama 地址，用于提示「留空会连哪里」 */
  const [ollamaBaseUrl, setOllamaBaseUrl] = useState('')
  const isOllama = preset === 'ollama'
  const isCustom = preset === 'custom'
  const linked = providerId !== null

  useEffect(() => {
    if (!isOllama) return
    api
      .listOllamaModels()
      .then((r) => {
        setOllamaModels(r.models)
        setOllamaBaseUrl(r.base_url ?? '')
      })
      .catch(() => setOllamaModels([]))
  }, [isOllama])

  function validate(): string {
    if (!modelId.trim()) return '模型 ID 不能为空'
    if (linked) return ''
    if (!isOllama && !apiKey.trim()) return 'API 密钥不能为空'
    if (isCustom && !baseUrl.trim()) return '请求地址不能为空'
    return ''
  }

  async function fetchUpstream() {
    setFetching(true)
    setUpstreamMsg('')
    try {
      const res = await api.discoverModels({
        provider: preset,
        provider_id: providerId,
        base_url: linked ? null : baseUrl.trim() || null,
        api_key: linked ? null : apiKey.trim() || null,
      })
      setUpstream(res.models)
      setUpstreamOpen(true)
      setUpstreamMsg(
        res.count > 0 ? `获取到 ${res.count} 个模型` : '上游没有返回可用的模型',
      )
    } catch (e) {
      setUpstreamMsg(e instanceof ApiError ? e.message : '获取失败')
    } finally {
      setFetching(false)
    }
  }

  async function addFromUpstream(name: string) {
    setAdding(name)
    setUpstreamMsg('')
    try {
      const created = await api.createCatalogModel({
        provider_id: providerId,
        provider: preset,
        model_name: name,
        base_url: linked ? null : baseUrl.trim() || null,
        api_key: linked ? null : apiKey.trim() || null,
        temperature: null,
      })
      // 首次添加后就有了供应商，后续模型自动复用同一份密钥
      setProviderId(created.provider_id)
      setAdded((prev) => (prev.includes(name) ? prev : [...prev, name]))
      setModelId(name)
      await onChanged()
    } catch (e) {
      setUpstreamMsg(e instanceof ApiError ? e.message : '添加失败')
    } finally {
      setAdding('')
    }
  }

  async function testConnection() {
    const invalid = validate()
    if (invalid) return setError(invalid)

    setTesting(true)
    setError('')
    setTestResult(null)
    try {
      const res = await api.testCatalogModel({
        provider: preset,
        provider_id: providerId,
        model_name: modelId.trim(),
        base_url: linked ? null : baseUrl.trim() || null,
        api_key: linked ? null : apiKey.trim() || null,
      })
      setTestResult({ ok: true, text: res.message })
    } catch (e) {
      setTestResult({ ok: false, text: e instanceof ApiError ? e.message : '连接失败' })
    } finally {
      setTesting(false)
    }
  }

  async function syncOllama() {
    setSyncing(true)
    setSyncMsg('')
    try {
      const list = await api.syncOllama()
      const count = list.filter((m) => m.provider === 'ollama').length
      setSyncMsg(`已同步，目录里的 Ollama 模型共 ${count} 个`)
      await onChanged()
    } catch (e) {
      setSyncMsg(e instanceof ApiError ? e.message : '同步失败')
    } finally {
      setSyncing(false)
    }
  }

  async function submit() {
    const invalid = validate()
    if (invalid) return setError(invalid)

    setSaving(true)
    setError('')
    try {
      await api.createCatalogModel({
        provider_id: providerId,
        provider: preset,
        model_name: modelId.trim(),
        base_url: linked ? null : baseUrl.trim() || null,
        api_key: linked ? null : apiKey.trim() || null,
        temperature: temperature ? Number(temperature) : null,
        thinking_enabled: thinkingEnabled,
        thinking_effort: thinkingEffort,
      })
      onSaved()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '保存失败')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="dialog-mask">
      <div className="dialog">
        <div className="dialog-head">
          <span>
            {target.mode === 'existing' ? `向 ${providerLabel(preset)} 添加模型` : `通过 ${providerLabel(preset)} 添加`}
          </span>
          <button type="button" className="dialog-close" onClick={onClose}>
            ×
          </button>
        </div>

        <div className="dialog-body add-body">
          <div className="dialog-scroll">
            {linked && (
              <div className="form-row">
                <span className="form-label">供应商</span>
                <div className="linked-provider">
                  <b>{providerLabel(preset)}</b>
                  <span className="form-hint">
                    {target.mode === 'existing' && target.baseUrl
                      ? target.baseUrl
                      : baseUrl || '使用默认地址'}
                    {' · '}密钥已保存，无需重复填写
                  </span>
                </div>
              </div>
            )}

            {!linked && !isOllama && (
              <label className="form-row">
                <span className="form-label">
                  {isCustom ? <i className="req">*</i> : null}Base URL
                </span>
                <input
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  disabled={!isCustom}
                  placeholder="例如 https://api.openai.com/v1"
                />
                <span className="form-hint">
                  {isCustom
                    ? '兼容 OpenAI API 的服务端点，不要以斜杠结尾。'
                    : '内置地址，不可修改；需要自建端点请用「自定义供应商」。'}
                </span>
              </label>
            )}

            {!linked && isOllama && (
              <label className="form-row">
                <span className="form-label">Ollama 服务地址</span>
                <input
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  placeholder={ollamaBaseUrl || 'http://127.0.0.1:11434'}
                />
                <span className="form-hint">
                  留空默认使用当前地址（{ollamaBaseUrl || 'http://127.0.0.1:11434'}），
                  注意：需要启动Ollama服务
                </span>
              </label>
            )}

            {!linked && !isOllama && (
              <label className="form-row">
                <span className="form-label">
                  <i className="req">*</i>API 密钥
                </span>
                <span className="key-wrap">
                  <input
                    type={showKey ? 'text' : 'password'}
                    name="yitong-provider-api-key"
                    autoComplete="new-password"
                    data-lpignore="true"
                    data-1p-ignore="true"
                    spellCheck={false}
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                    placeholder="请输入 API Key"
                  />
                  <button
                    type="button"
                    className="eye"
                    title="按住查看"
                    onMouseDown={() => setShowKey(true)}
                    onMouseUp={() => setShowKey(false)}
                    onMouseLeave={() => setShowKey(false)}
                  >
                    ◉
                  </button>
                </span>
              </label>
            )}

            <div className="form-row">
              <div className="form-label-row">
                <span className="form-label">
                  <i className="req">*</i>模型 ID
                </span>
                <button
                  type="button"
                  className="ghost-btn mini"
                  disabled={fetching}
                  onClick={fetchUpstream}
                >
                  {fetching ? '获取中…' : '从上游获取'}
                </button>
              </div>
              <span className="model-id-wrap">
                <input
                  value={modelId}
                  onChange={(e) => setModelId(e.target.value)}
                  placeholder={isOllama ? '从列表选择，或直接输入模型名' : '例如 deepseek-chat'}
                  list={isOllama ? 'ollama-model-options' : undefined}
                />
                {isOllama && (
                  <datalist id="ollama-model-options">
                    {ollamaModels.map((m) => (
                      <option key={m} value={m} />
                    ))}
                  </datalist>
                )}
                {upstream && (
                  <button
                    type="button"
                    className="list-toggle"
                    title={upstreamOpen ? '收起列表' : '展开列表'}
                    onClick={() => setUpstreamOpen((v) => !v)}
                  >
                    {upstreamOpen ? '▴' : '▾'}
                  </button>
                )}
              </span>
              {upstreamMsg && <span className="form-hint">{upstreamMsg}</span>}
            </div>

            {upstream && upstreamOpen && (
              <div className="upstream-list">
                {upstream.length === 0 && <p className="panel-hint">上游没有返回可用的模型。</p>}
                {upstream.map((name) => (
                  <div key={name} className="upstream-row">
                    <button
                      type="button"
                      className="upstream-name"
                      title="填入模型 ID"
                      onClick={() => setModelId(name)}
                    >
                      {name}
                    </button>
                    <button
                      type="button"
                      className="ghost-btn mini"
                      disabled={added.includes(name) || adding === name}
                      onClick={() => addFromUpstream(name)}
                    >
                      {added.includes(name) ? '已添加' : adding === name ? '添加中…' : '添加'}
                    </button>
                  </div>
                ))}
              </div>
            )}

            {isOllama && (
              <div className="form-row">
                <span className="form-label">本机已安装模型</span>
                <button type="button" className="ghost-btn" disabled={syncing} onClick={syncOllama}>
                  {syncing ? '同步中…' : '从 Ollama 同步全部模型'}
                </button>
                <span className="form-hint">
                  {syncMsg || '会把本机模型一次性加入目录，已存在的不重复。'}
                </span>
              </div>
            )}

            <div className="row">
              <span>思考模式</span>
              <button
                type="button"
                className={thinkingEnabled ? 'switch on' : 'switch'}
                aria-pressed={thinkingEnabled}
                onClick={() => setThinkingEnabled((value) => !value)}
              >
                <span className="knob" />
              </button>
            </div>
            <p className="form-hint">
              只有拥有深度思考功能的模型开启才有效；开启后首字延迟和输出 token 会增加。
            </p>

            {thinkingEnabled && (
              <ThinkingLevel value={thinkingEffort} onChange={setThinkingEffort} />
            )}
          </div>

          <div className="advanced-dock">
            {error && <div className="panel-error">{error}</div>}

            {testResult && (
              <div className={testResult.ok ? 'test-ok' : 'panel-error'}>{testResult.text}</div>
            )}

            <button
              type="button"
              className="advanced-toggle"
              onClick={() => setShowAdvanced((v) => !v)}
            >
              高级配置 {showAdvanced ? '▾' : '›'}
            </button>

            {showAdvanced && (
              <div className="advanced-box">
                <label className="form-row">
                  <span className="form-label">Temperature</span>
                  <input
                    value={temperature}
                    onChange={(e) => setTemperature(e.target.value)}
                    placeholder="0 ~ 2，留空用默认"
                    inputMode="decimal"
                  />
                </label>
              </div>
            )}
          </div>
        </div>

        <div className="dialog-foot">
          <button type="button" className="ghost-btn" disabled={testing} onClick={testConnection}>
            {testing ? '测试中…' : '测试连通性'}
          </button>
          <div className="foot-btns">
            <button type="button" className="ghost-btn" onClick={onClose}>
              取消
            </button>
            <button type="button" className="primary-btn" disabled={saving} onClick={submit}>
              {saving ? '添加中…' : '添加模型'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

/* ---------- 思考等级滑动条 ---------- */

function ThinkingLevel({
  value,
  onChange,
}: {
  value: 'high' | 'max'
  onChange: (value: 'high' | 'max') => void
}) {
  return (
    <div className="thinking-level">
      <span>标准</span>
      <input
        type="range"
        min={0}
        max={1}
        step={1}
        value={value === 'max' ? 1 : 0}
        onChange={(event) => onChange(Number(event.target.value) === 1 ? 'max' : 'high')}
      />
      <span>最高</span>
      <b>{value === 'max' ? '最高' : '标准'}</b>
    </div>
  )
}

/* ---------- 编辑已添加的模型 ---------- */

function EditModelDialog({
  model,
  onClose,
  onSaved,
}: {
  model: CatalogModel
  onClose: () => void
  onSaved: () => void
}) {
  const [modelName, setModelName] = useState(model.model_name)
  const [temperature, setTemperature] = useState(
    model.temperature === null ? '' : String(model.temperature),
  )
  const [thinkingEnabled, setThinkingEnabled] = useState(model.thinking_enabled)
  const [thinkingEffort, setThinkingEffort] = useState<'high' | 'max'>(
    model.thinking_effort,
  )
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  async function submit() {
    const name = modelName.trim()
    if (!name) {
      setError('模型 ID 不能为空')
      return
    }

    setSaving(true)
    setError('')
    try {
      await api.updateCatalogModel(model.id, {
        model_name: name,
        temperature: temperature ? Number(temperature) : undefined,
        thinking_enabled: thinkingEnabled,
        thinking_effort: thinkingEffort,
      })
      onSaved()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '保存失败')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="dialog-mask">
      <div className="dialog">
        <div className="dialog-head">
          <span>编辑模型</span>
          <button type="button" className="dialog-close" onClick={onClose}>
            ×
          </button>
        </div>

        <div className="dialog-body add-body">
          <div className="dialog-scroll">
            <div className="form-row">
              <span className="form-label">供应商</span>
              <div className="linked-provider">
                <b>{model.provider_name}</b>
                <span className="form-hint">
                  {model.base_url || '使用默认地址'} · 密钥已保存，编辑不会改动
                </span>
              </div>
            </div>

            <label className="form-row">
              <span className="form-label">
                <i className="req">*</i>模型 ID
              </span>
              <input
                value={modelName}
                onChange={(e) => setModelName(e.target.value)}
                placeholder="例如 deepseek-chat"
              />
            </label>

            <div className="row">
              <span>思考模式</span>
              <button
                type="button"
                className={thinkingEnabled ? 'switch on' : 'switch'}
                aria-pressed={thinkingEnabled}
                onClick={() => setThinkingEnabled((value) => !value)}
              >
                <span className="knob" />
              </button>
            </div>
            <p className="form-hint">
              只有拥有深度思考功能的模型开启才有效；开启后首字延迟和输出 token 会增加。
            </p>

            {thinkingEnabled && (
              <ThinkingLevel value={thinkingEffort} onChange={setThinkingEffort} />
            )}
          </div>

          <div className="advanced-dock">
            {error && <div className="panel-error">{error}</div>}

            <button
              type="button"
              className="advanced-toggle"
              onClick={() => setShowAdvanced((v) => !v)}
            >
              高级配置 {showAdvanced ? '▾' : '›'}
            </button>

            {showAdvanced && (
              <div className="advanced-box">
                <label className="form-row">
                  <span className="form-label">Temperature</span>
                  <input
                    value={temperature}
                    onChange={(e) => setTemperature(e.target.value)}
                    placeholder="0 ~ 2，留空用默认"
                    inputMode="decimal"
                  />
                </label>
              </div>
            )}
          </div>
        </div>

        <div className="dialog-foot">
          <span className="foot-hint">保存后立即影响后续对话，不会改动供应商密钥。</span>
          <div className="foot-btns">
            <button type="button" className="ghost-btn" onClick={onClose}>
              取消
            </button>
            <button type="button" className="primary-btn" disabled={saving} onClick={submit}>
              {saving ? '保存中…' : '保存'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
