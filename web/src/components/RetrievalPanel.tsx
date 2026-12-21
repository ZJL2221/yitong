import { useEffect, useRef, useState } from 'react'
import { ApiError, api } from '../api/client'
import type {
  RagSettings,
  RetrievalModel,
  RetrievalModelInput,
  RetrievalModelKind,
  RetrievalProvider,
} from '../types'
import './retrieval.css'

const PROVIDER_LABEL: Record<RetrievalProvider, string> = {
  ollama: 'Ollama',
  openai: 'OpenAI 兼容',
  llamacpp: 'llama.cpp',
}

/** 文档检索设置：全局配置，仅管理员可见。 */
export default function RetrievalPanel({ showTitle = true }: { showTitle?: boolean }) {
  const [settings, setSettings] = useState<RagSettings | null>(null)
  const [models, setModels] = useState<Record<RetrievalModelKind, RetrievalModel[]>>({
    embedding: [],
    rerank: [],
  })
  const [openPicker, setOpenPicker] = useState<RetrievalModelKind | null>(null)
  const [modalKind, setModalKind] = useState<RetrievalModelKind | null>(null)
  const [editing, setEditing] = useState<RetrievalModel | null>(null)
  const [deleting, setDeleting] = useState<RetrievalModel | null>(null)
  const [deleteError, setDeleteError] = useState('')
  const [msg, setMsg] = useState('')
  const [msgOk, setMsgOk] = useState(false)
  const [chunkSize, setChunkSize] = useState('')
  const [chunkOverlap, setChunkOverlap] = useState('')

  function applySettings(next: RagSettings) {
    setSettings(next)
    setChunkSize(String(next.chunk_size))
    setChunkOverlap(String(next.chunk_overlap))
  }

  async function reloadModels() {
    const [embedding, rerank] = await Promise.all([
      api.listRetrievalModels('embedding'),
      api.listRetrievalModels('rerank'),
    ])
    setModels({ embedding, rerank })
  }

  async function reloadSettings() {
    applySettings(await api.getRagSettings())
  }

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const [next, embedding, rerank] = await Promise.all([
          api.getRagSettings(),
          api.listRetrievalModels('embedding'),
          api.listRetrievalModels('rerank'),
        ])
        if (!active) return
        applySettings(next)
        setModels({ embedding, rerank })
      } catch (e) {
        if (!active) return
        setMsgOk(false)
        setMsg(e instanceof ApiError ? e.message : '读取失败')
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [])

  async function update(patch: Partial<RagSettings>) {
    if (!settings) return
    setSettings({ ...settings, ...patch })
    setMsg('')
    try {
      const next = await api.updateRagSettings(patch)
      applySettings(next)
      setMsgOk(true)
      setMsg(
        next.needs_reindex
          ? '已保存；需要到「文档」面板重建索引后才会生效'
          : '已保存，下一次检索生效',
      )
    } catch (e) {
      setMsgOk(false)
      setMsg(e instanceof ApiError ? e.message : '保存失败')
    }
  }

  async function toggleEnabled() {
    if (!settings) return
    await update({ enabled: !settings.enabled })
  }

  async function selectModel(kind: RetrievalModelKind, model: RetrievalModel) {
    setOpenPicker(null)
    await update(
      kind === 'embedding'
        ? { embedding_model_id: model.id }
        : { rerank_model_id: model.id },
    )
  }

  async function clearRerank() {
    setOpenPicker(null)
    await update({ rerank_model_id: null })
  }

  async function saveChunks() {
    if (!settings) return
    const size = Number(chunkSize)
    const overlap = Number(chunkOverlap)
    if (!Number.isInteger(size) || !Number.isInteger(overlap)) {
      setMsgOk(false)
      setMsg('块大小和块重叠必须是整数')
      return
    }
    if (overlap < 0 || size < 100) {
      setMsgOk(false)
      setMsg('块大小至少 100，块重叠不能为负数')
      return
    }
    if (overlap >= size) {
      setMsgOk(false)
      setMsg('块重叠必须小于块大小')
      return
    }
    if (size === settings.chunk_size && overlap === settings.chunk_overlap) return
    await update({ chunk_size: size, chunk_overlap: overlap })
  }

  function openAdd(kind: RetrievalModelKind) {
    setOpenPicker(null)
    setEditing(null)
    setModalKind(kind)
  }

  function openEdit(model: RetrievalModel) {
    setOpenPicker(null)
    setEditing(model)
    setModalKind(model.kind)
  }

  async function handleSaved(kind: RetrievalModelKind, model: RetrievalModel, isNew: boolean) {
    setModalKind(null)
    setEditing(null)
    try {
      await reloadModels()
      if (isNew) {
        await update(
          kind === 'embedding'
            ? { embedding_model_id: model.id }
            : { rerank_model_id: model.id },
        )
      } else {
        await reloadSettings()
        setMsgOk(true)
        setMsg('模型配置已更新')
      }
    } catch (e) {
      setMsgOk(false)
      setMsg(e instanceof ApiError ? e.message : '模型已保存，但刷新失败')
    }
  }

  async function confirmDelete() {
    if (!deleting) return
    setDeleteError('')
    try {
      await api.deleteRetrievalModel(deleting.id)
      setDeleting(null)
      await reloadModels()
      await reloadSettings()
      setMsgOk(true)
      setMsg('模型已删除')
    } catch (e) {
      setDeleteError(e instanceof ApiError ? e.message : '删除失败')
    }
  }

  if (!settings) return <p className="panel-hint">正在加载…</p>

  // 以实际切片数判断索引是否建立：只靠时间戳会因为历史数据缺失而误报
  const indexInfo =
    settings.chunk_count > 0
      ? `当前索引：${settings.index_dim ?? '—'} 维 · ${settings.chunk_count} 个切片${
          settings.indexed_at
            ? ` · 更新于 ${new Date(settings.indexed_at).toLocaleString('zh-CN')}`
            : ''
        }`
      : '当前索引尚未建立'
  const disabled = !settings.enabled

  return (
    <div>
      {showTitle && <h3 className="panel-title">文档检索设置</h3>}

      <div className="retrieval-master">
        <div className="retrieval-master-text">
          <b>RAG 检索</b>
          <p className="form-hint">
            关闭后不检索知识库，文档上传、重试与重建索引也会停用。
          </p>
        </div>
        <button
          type="button"
          className={settings.enabled ? 'switch on' : 'switch'}
          role="switch"
          aria-checked={settings.enabled}
          aria-label="RAG 检索开关"
          onClick={() => void toggleEnabled()}
        >
          <span className="knob" />
        </button>
      </div>

      {settings.reindex_status === 'running' && (
        <div className="reindex-banner running">
          <b>正在重建索引</b>
          <span>完成前检索不可用，请不要重复触发。</span>
        </div>
      )}
      {settings.reindex_status === 'failed' && (
        <div className="reindex-banner bad">
          <b>上次重建失败</b>
          <span>{settings.reindex_error || '请查看日志后重试'}</span>
        </div>
      )}
      {settings.reindex_status === 'partial' && (
        <div className="reindex-banner warn">
          <b>重建完成，但有文档失败</b>
          <span>{settings.reindex_error}</span>
        </div>
      )}
      {settings.needs_reindex && settings.reindex_status !== 'running' && (
        <div className="reindex-banner warn">
          <b>需要重建索引</b>
          <span>向量模型或切片参数已修改，请到「文档」面板点击「重建索引」。</span>
        </div>
      )}
      {disabled && (
        <p className="form-hint retrieval-off-hint">
          RAG 检索已关闭；打开开关后才能调整下面的设置。
        </p>
      )}

      <div className={disabled ? 'retrieval-body disabled' : 'retrieval-body'}>
        <div className="retrieval-block">
          <div className="retrieval-block-head">
            <span className="retrieval-block-title">向量模型</span>
          </div>
          <ModelPicker
            value={settings.embedding_model || '未选择'}
            provider={settings.embedding_model ? settings.embedding_provider : null}
            activeId={settings.embedding_model_id}
            models={models.embedding}
            open={openPicker === 'embedding'}
            disabled={disabled}
            onToggle={() => setOpenPicker(openPicker === 'embedding' ? null : 'embedding')}
            onClose={() => setOpenPicker(null)}
            onSelect={(model) => void selectModel('embedding', model)}
            onEdit={openEdit}
            onDelete={(model) => {
              setDeleteError('')
              setDeleting(model)
            }}
            onAdd={() => openAdd('embedding')}
          />
          <p className="form-hint">
            决定文档和问题如何变成向量；更换模型或维度后需要重建索引。
          </p>
        </div>

        <div className="retrieval-block">
          <div className="retrieval-block-head">
            <span className="retrieval-block-title">重排模型</span>
            <span className="retrieval-block-meta">
              {settings.rerank_model ? PROVIDER_LABEL[settings.rerank_provider] : '未启用'}
            </span>
          </div>
          <ModelPicker
            value={settings.rerank_model || '不使用重排'}
            provider={settings.rerank_model ? settings.rerank_provider : null}
            activeId={settings.rerank_model_id}
            models={models.rerank}
            open={openPicker === 'rerank'}
            disabled={disabled}
            onToggle={() => setOpenPicker(openPicker === 'rerank' ? null : 'rerank')}
            onClose={() => setOpenPicker(null)}
            onSelect={(model) => void selectModel('rerank', model)}
            onEdit={openEdit}
            onDelete={(model) => {
              setDeleteError('')
              setDeleting(model)
            }}
            onClear={() => void clearRerank()}
            onAdd={() => openAdd('rerank')}
          />
          <p className="form-hint">
            Ollama 没有重排接口：本地用 llama.cpp，或填兼容 /v1/rerank 的服务；留空则不重排。
          </p>
        </div>

        <div className="row">
          <span>混合检索（RAG【向量】+ BM25【关键词】）</span>
          <button
            type="button"
            className={settings.hybrid_search ? 'switch on' : 'switch'}
            role="switch"
            aria-checked={settings.hybrid_search}
            disabled={disabled}
            onClick={() => void update({ hybrid_search: !settings.hybrid_search })}
          >
            <span className="knob" />
          </button>
        </div>

        <label className="form-row" style={{ marginTop: 'var(--sp-4)' }}>
          <span className="form-label">块大小（Chunk Size）</span>
          <input
            type="number"
            min={100}
            max={4000}
            value={chunkSize}
            disabled={disabled}
            onChange={(e) => setChunkSize(e.target.value)}
            onBlur={() => void saveChunks()}
          />
          <span className="form-hint">每个文本块的最大大小。</span>
        </label>

        <label className="form-row">
          <span className="form-label">块重叠（Chunk Overlap）</span>
          <input
            type="number"
            min={0}
            max={2000}
            value={chunkOverlap}
            disabled={disabled}
            onChange={(e) => setChunkOverlap(e.target.value)}
            onBlur={() => void saveChunks()}
          />
          <span className="form-hint">
            邻近块之间保留重叠；修改后需要重建索引，改回原值不需要。
          </span>
        </label>

        <label className="form-row">
          <span className="form-label">Top K（返回给模型的片段数）</span>
          <input
            type="number"
            min={1}
            max={20}
            value={settings.top_k}
            disabled={disabled}
            onChange={(e) => setSettings({ ...settings, top_k: Number(e.target.value) })}
            onBlur={() => void update({ top_k: settings.top_k })}
          />
        </label>

        <label className="form-row">
          <span className="form-label">重排候选数</span>
          <input
            type="number"
            min={1}
            max={50}
            value={settings.rerank_top_n}
            disabled={disabled}
            onChange={(e) =>
              setSettings({ ...settings, rerank_top_n: Number(e.target.value) })
            }
            onBlur={() => void update({ rerank_top_n: settings.rerank_top_n })}
          />
        </label>

        <p className="form-hint" style={{ marginTop: 'var(--sp-3)' }}>
          {indexInfo}
        </p>
      </div>

      {msg ? (
        <p className={msgOk ? 'panel-ok' : 'panel-error'}>{msg}</p>
      ) : (
        <p className="panel-hint">配置保存在服务端，对所有用户生效。</p>
      )}

      {modalKind && (
        <AddModelDialog
          kind={modalKind}
          model={editing}
          onClose={() => {
            setModalKind(null)
            setEditing(null)
          }}
          onSaved={(model) => void handleSaved(modalKind, model, editing === null)}
        />
      )}

      {deleting && (
        <DeleteDialog
          model={deleting}
          error={deleteError}
          onClose={() => setDeleting(null)}
          onConfirm={() => void confirmDelete()}
        />
      )}
    </div>
  )
}

function ModelPicker({
  value,
  provider,
  activeId,
  models,
  open,
  disabled,
  onToggle,
  onClose,
  onSelect,
  onEdit,
  onDelete,
  onClear,
  onAdd,
}: {
  value: string
  provider: RetrievalProvider | null
  activeId: number | null
  models: RetrievalModel[]
  open: boolean
  disabled: boolean
  onToggle: () => void
  onClose: () => void
  onSelect: (model: RetrievalModel) => void
  onEdit: (model: RetrievalModel) => void
  onDelete: (model: RetrievalModel) => void
  onClear?: () => void
  onAdd: () => void
}) {
  const boxRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    function handle(event: MouseEvent) {
      if (boxRef.current && !boxRef.current.contains(event.target as Node)) onClose()
    }
    document.addEventListener('mousedown', handle)
    return () => document.removeEventListener('mousedown', handle)
  }, [open, onClose])

  const ordered = [...models].sort(
    (a, b) => Number(b.id === activeId) - Number(a.id === activeId),
  )

  return (
    <div className="retrieval-picker" ref={boxRef}>
      <button
        type="button"
        className="retrieval-trigger"
        onClick={onToggle}
        disabled={disabled}
      >
        <span className="retrieval-current">
          <span className={value && value !== '未选择' ? '' : 'retrieval-placeholder'}>
            {value}
          </span>
          {provider && <span className="retrieval-provider">{PROVIDER_LABEL[provider]}</span>}
        </span>
        <span className="retrieval-chevron" aria-hidden="true">
          ⌄
        </span>
      </button>

      {open && !disabled && (
        <div className="retrieval-menu" role="listbox">
          {ordered.length === 0 && <p className="retrieval-menu-empty">还没有添加模型</p>}
          {ordered.map((model) => (
            <div
              key={model.id}
              className={
                model.id === activeId ? 'retrieval-option-row on' : 'retrieval-option-row'
              }
            >
              <button type="button" className="retrieval-option" onClick={() => onSelect(model)}>
                <span className="retrieval-option-main">
                  <b>{model.name}</b>
                  <em>
                    {PROVIDER_LABEL[model.provider]}
                    {model.dim ? ` · ${model.dim} 维` : ''}
                  </em>
                </span>
                {model.id === activeId && <span className="retrieval-check">✓</span>}
              </button>
              <span className="retrieval-option-actions">
                <button type="button" onClick={() => onEdit(model)}>
                  修改
                </button>
                <button type="button" className="danger" onClick={() => onDelete(model)}>
                  删除
                </button>
              </span>
            </div>
          ))}

          {onClear && (
            <div className="retrieval-option-row">
              <button type="button" className="retrieval-option muted" onClick={onClear}>
                <span className="retrieval-option-main">
                  <b>不使用重排</b>
                </span>
              </button>
            </div>
          )}

          <button type="button" className="retrieval-add" onClick={onAdd}>
            ＋ 添加模型
          </button>
        </div>
      )}
    </div>
  )
}

function AddModelDialog({
  kind,
  model,
  onClose,
  onSaved,
}: {
  kind: RetrievalModelKind
  model: RetrievalModel | null
  onClose: () => void
  onSaved: (model: RetrievalModel) => void
}) {
  const isEdit = model !== null
  const isEmbedding = kind === 'embedding'
  const [name, setName] = useState(model?.name ?? '')
  const [provider, setProvider] = useState<RetrievalProvider>(() => {
    if (model) {
      // 旧的本地重排记录标的是 ollama，实际上由 llama.cpp 提供
      return kind === 'rerank' && model.provider === 'ollama' ? 'llamacpp' : model.provider
    }
    return isEmbedding ? 'ollama' : 'llamacpp'
  })
  const [baseUrl, setBaseUrl] = useState(model?.base_url ?? '')
  const [apiKey, setApiKey] = useState('')
  const [dim, setDim] = useState(model?.dim ? String(model.dim) : '')
  const [testing, setTesting] = useState(false)
  const [saving, setSaving] = useState(false)
  const [result, setResult] = useState('')
  const [error, setError] = useState('')

  const title = isEdit
    ? isEmbedding
      ? '修改向量模型'
      : '修改重排模型'
    : isEmbedding
      ? '添加向量模型'
      : '添加重排模型'

  const providerOptions: { value: RetrievalProvider; label: string }[] = isEmbedding
    ? [
        { value: 'ollama', label: 'Ollama' },
        { value: 'openai', label: 'OpenAI 兼容' },
      ]
    : [
        { value: 'llamacpp', label: 'llama.cpp' },
        { value: 'openai', label: 'OpenAI 兼容' },
      ]

  function validate(): string {
    if (!name.trim()) return '请先填写模型 ID'
    if (provider !== 'ollama' && !baseUrl.trim()) return '请填写 Base URL'
    if (isEmbedding && dim.trim()) {
      const value = Number(dim)
      if (!Number.isInteger(value) || value < 1 || value > 2000) {
        return '向量维度需在 1 到 2000 之间'
      }
    }
    return ''
  }

  function payload(): RetrievalModelInput {
    return {
      kind,
      name: name.trim(),
      provider,
      base_url: baseUrl.trim() || null,
      api_key: provider === 'openai' ? apiKey.trim() || null : null,
      dim: isEmbedding && dim.trim() ? Number(dim) : null,
    }
  }

  function friendlyError(e: unknown): string {
    if (e instanceof ApiError) {
      if (e.status === 422) return '填写内容有误，请检查模型 ID、Base URL 和向量维度'
      return e.message
    }
    return '请求失败，请稍后再试'
  }

  async function test() {
    const problem = validate()
    if (problem) {
      setError(problem)
      setResult('')
      return
    }
    setTesting(true)
    setError('')
    setResult('')
    try {
      const next = await api.testRetrievalModel(payload())
      setResult(next.message)
    } catch (e) {
      setError(friendlyError(e))
    } finally {
      setTesting(false)
    }
  }

  async function save() {
    const problem = validate()
    if (problem) {
      setError(problem)
      return
    }
    setSaving(true)
    setError('')
    try {
      const saved = isEdit
        ? await api.updateRetrievalModel(model.id, payload())
        : await api.createRetrievalModel(payload())
      onSaved(saved)
    } catch (e) {
      setError(friendlyError(e))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="dialog-mask">
      <div className="dialog" role="dialog" aria-label={title}>
        <div className="dialog-head">
          <span>{title}</span>
          <button type="button" className="dialog-close" onClick={onClose} aria-label="关闭">
            ×
          </button>
        </div>
        <div className="dialog-body">
          <label className="form-row">
            <span className="form-label">模型 ID</span>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={isEmbedding ? '输入向量模型 ID' : '输入重排模型 ID'}
            />
          </label>

          <div className="form-row">
            <span className="form-label">供应商</span>
            <div className="seg">
              {providerOptions.map((item) => (
                <button
                  key={item.value}
                  type="button"
                  className={provider === item.value ? 'on' : ''}
                  onClick={() => setProvider(item.value)}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          <label className="form-row">
            <span className="form-label">Base URL</span>
            <input
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder={
                provider === 'ollama'
                  ? '留空使用服务端默认 Ollama 地址'
                  : isEmbedding
                    ? 'https://api.example.com/v1'
                    : 'http://127.0.0.1:8080'
              }
            />
          </label>

          {provider === 'openai' && (
            <label className="form-row">
              <span className="form-label">API Key</span>
              <input
                type="password"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={isEdit ? '留空沿用已保存的 Key' : 'sk-...'}
                autoComplete="new-password"
              />
              <span className="form-hint">Key 会加密保存，接口只返回是否已填写。</span>
            </label>
          )}

          {isEmbedding && (
            <label className="form-row">
              <span className="form-label">向量维度（可选）</span>
              <input
                type="number"
                min={1}
                max={2000}
                value={dim}
                onChange={(e) => setDim(e.target.value)}
                placeholder="留空自动探测"
              />
              <span className="form-hint">
                保存前会真实调用一次；OpenAI 3 系列可填 1024，其他模型留空即可。
              </span>
            </label>
          )}

          {provider === 'ollama' && <p className="form-hint">Ollama 不需要 API Key。</p>}
          {provider === 'llamacpp' && (
            <p className="form-hint">
              llama.cpp 不需要 API Key；地址需要能提供 /v1/rerank 或 /rerank。
            </p>
          )}

          {result && <p className="panel-ok">{result}</p>}
          {error && <p className="panel-error">{error}</p>}
        </div>
        <div className="dialog-foot">
          <button
            type="button"
            className="ghost-btn"
            onClick={() => void test()}
            disabled={testing || saving}
          >
            {testing ? '测试中…' : '测试连接'}
          </button>
          <button
            type="button"
            className="primary-btn"
            onClick={() => void save()}
            disabled={saving}
          >
            {saving ? '保存中…' : isEdit ? '保存修改' : '保存并启用'}
          </button>
        </div>
      </div>
    </div>
  )
}

function DeleteDialog({
  model,
  error,
  onClose,
  onConfirm,
}: {
  model: RetrievalModel
  error: string
  onClose: () => void
  onConfirm: () => void
}) {
  return (
    <div className="dialog-mask">
      <div className="dialog retrieval-confirm" role="dialog" aria-label="删除模型">
        <div className="dialog-head">
          <span>删除模型</span>
          <button type="button" className="dialog-close" onClick={onClose} aria-label="关闭">
            ×
          </button>
        </div>
        <div className="dialog-body">
          <p>
            删除「{model.name}」？如果它正在使用，需要先在检索设置里切换到别的模型。
          </p>
          {error && <p className="panel-error">{error}</p>}
        </div>
        <div className="dialog-foot">
          <button type="button" className="ghost-btn" onClick={onClose}>
            取消
          </button>
          <button type="button" className="retrieval-danger" onClick={onConfirm}>
            删除
          </button>
        </div>
      </div>
    </div>
  )
}
