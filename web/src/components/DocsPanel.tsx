import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { ApiError, api } from '../api/client'
import type { DocItem, DocListResponse, RagSettings } from '../types'
import './docs.css'

interface TreeNode {
  name: string
  path: string
  children: TreeNode[]
  doc?: DocItem
}

function buildTree(docs: DocItem[]): TreeNode[] {
  const root: TreeNode = { name: '', path: '', children: [] }

  for (const doc of docs) {
    const parts = doc.rel_path.split('/')
    let node = root
    let prefix = ''
    parts.forEach((part, index) => {
      prefix = prefix ? `${prefix}/${part}` : part
      if (index === parts.length - 1) {
        node.children.push({ name: part, path: prefix, children: [], doc })
        return
      }
      let folder = node.children.find((child) => !child.doc && child.name === part)
      if (!folder) {
        folder = { name: part, path: prefix, children: [] }
        node.children.push(folder)
      }
      node = folder
    })
  }

  const sort = (nodes: TreeNode[]) => {
    nodes.sort((a, b) => Number(Boolean(a.doc)) - Number(Boolean(b.doc)) || a.name.localeCompare(b.name))
    nodes.forEach((node) => sort(node.children))
  }
  sort(root.children)
  return root.children
}

function countFiles(node: TreeNode): number {
  if (node.doc) return 1
  return node.children.reduce((sum, child) => sum + countFiles(child), 0)
}

interface DocTarget {
  kind: 'file' | 'folder'
  id?: number
  path: string
  name: string
}

interface DocMenuState extends DocTarget {
  top: number
  right: number
}

export default function DocsPanel({ showTitle = true }: { showTitle?: boolean }) {
  const [data, setData] = useState<DocListResponse | null>(null)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [uploading, setUploading] = useState(false)
  const [retrying, setRetrying] = useState<number | null>(null)
  const [rag, setRag] = useState<RagSettings | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [reindexBusy, setReindexBusy] = useState(false)
  const [reindexNote, setReindexNote] = useState('')
  const [menu, setMenu] = useState<DocMenuState | null>(null)
  const [deleting, setDeleting] = useState<DocTarget | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [deleteError, setDeleteError] = useState('')
  // 目录默认折叠；展开/折叠全部靠重建子树实现，避免逐层维护展开状态
  const [treeOpen, setTreeOpen] = useState(false)
  const [treeKey, setTreeKey] = useState(0)

  const fileRef = useRef<HTMLInputElement>(null)
  const folderRef = useRef<HTMLInputElement>(null)

  async function reload() {
    try {
      setData(await api.listDocuments())
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '加载失败')
    }
  }

  useEffect(() => {
    // 首屏加载：setState 在 await 之后，用 active 防止组件卸载后写入
    let active = true
    async function load() {
      try {
        const [next, settings] = await Promise.all([
          api.listDocuments(),
          api.getRagSettings().catch(() => null),
        ])
        if (!active) return
        setData(next)
        setRag(settings)
      } catch (e) {
        if (active) setError(e instanceof ApiError ? e.message : '加载失败')
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [])

  // 文件夹选择的属性不在 React 类型里，挂载后手动加
  useEffect(() => {
    folderRef.current?.setAttribute('webkitdirectory', '')
    folderRef.current?.setAttribute('directory', '')
  }, [])

  const hasActive = data?.documents.some((d) => d.status === 'pending' || d.status === 'processing') ?? false
  const reindexRunning = rag?.reindex_status === 'running'

  useEffect(() => {
    if (!hasActive && !reindexRunning) return
    const timer = window.setInterval(() => {
      api.listDocuments().then(setData).catch(() => {})
      api.getRagSettings().then(setRag).catch(() => {})
    }, 1500)
    return () => window.clearInterval(timer)
  }, [hasActive, reindexRunning])

  useEffect(() => {
    if (!menu) return
    function close(event: MouseEvent) {
      if (!(event.target as HTMLElement).closest('.doc-menu')) setMenu(null)
    }
    function dismiss() {
      setMenu(null)
    }
    document.addEventListener('mousedown', close)
    window.addEventListener('scroll', dismiss, true)
    window.addEventListener('resize', dismiss)
    return () => {
      document.removeEventListener('mousedown', close)
      window.removeEventListener('scroll', dismiss, true)
      window.removeEventListener('resize', dismiss)
    }
  }, [menu])

  function openDocMenu(event: React.MouseEvent<HTMLButtonElement>, target: DocTarget) {
    event.preventDefault()
    event.stopPropagation()
    const rect = event.currentTarget.getBoundingClientRect()
    setMenu({
      ...target,
      top: Math.min(rect.bottom + 4, window.innerHeight - 110),
      right: Math.max(8, window.innerWidth - rect.right),
    })
  }

  async function exportTarget(target: DocTarget) {
    setMenu(null)
    setError('')
    try {
      const result =
        target.kind === 'file'
          ? await api.exportDocument(target.id as number)
          : await api.exportFolder(target.path)
      const url = URL.createObjectURL(result.blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = result.filename || target.name
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      // 立即 revoke 在部分浏览器会取消下载，延迟一秒再释放
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '导出失败')
    }
  }

  async function removeTarget() {
    if (!deleting) return
    setDeleteBusy(true)
    setDeleteError('')
    try {
      if (deleting.kind === 'file') {
        await api.deleteDocument(deleting.id as number)
      } else {
        await api.deleteFolder(deleting.path)
      }
      setDeleting(null)
      await reload()
      setNote('已从文档列表移除；向量库暂未变化，下次重建索引后才会彻底消失')
    } catch (e) {
      setDeleteError(e instanceof ApiError ? e.message : '删除失败')
    } finally {
      setDeleteBusy(false)
    }
  }

  async function startReindex() {
    setConfirming(false)
    setReindexBusy(true)
    setError('')
    setReindexNote('')
    try {
      await api.reindexDocuments()
      setReindexNote('索引重建已开始，期间检索不可用')
      const [next, settings] = await Promise.all([api.listDocuments(), api.getRagSettings()])
      setData(next)
      setRag(settings)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '启动重建失败')
    } finally {
      setReindexBusy(false)
    }
  }

  async function upload(files: FileList | null) {
    if (!files || files.length === 0) return

    setUploading(true)
    setError('')
    setNote('')
    try {
      const list = Array.from(files)
      const paths = list.map((file) => file.webkitRelativePath || file.name)
      const result = await api.uploadDocuments(list, paths)

      const parts = [`已接收 ${result.created} 个文件`]
      if (result.skipped.length > 0) {
        const detail = result.skipped.map((item) => `${item.name}（${item.reason}）`).join('、')
        parts.push(`跳过 ${result.skipped.length} 个：${detail}`)
      }
      setNote(parts.join('；'))
      await reload()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '上传失败')
    } finally {
      setUploading(false)
      if (fileRef.current) fileRef.current.value = ''
      if (folderRef.current) folderRef.current.value = ''
    }
  }

  async function retry(id: number) {
    setRetrying(id)
    setError('')
    try {
      await api.retryDocument(id)
      await reload()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '重试失败')
    } finally {
      setRetrying(null)
    }
  }

  const batch = data?.batch
  const totalDone = data?.total_done ?? 0
  const percent = batch && batch.total > 0 ? Math.round((batch.done / batch.total) * 100) : 0
  const totalCount = data?.documents.length ?? 0
  const doneCount = data?.documents.filter((d) => d.status === 'done').length ?? 0
  const failedCount = data?.documents.filter((d) => d.status === 'failed').length ?? 0
  const ragDisabled = rag !== null && !rag.enabled

  let summary = '还没有上传文档'
  if (batch && batch.processing > 0) {
    summary = `正在处理 ${batch.done}/${batch.total} 个文件，请不要退出应用`
    if (batch.failed > 0) summary += `（${batch.failed} 个失败）`
  } else if (batch && batch.failed > 0) {
    summary = `处理结束，${batch.failed} 个文件失败，可点「重试」`
  } else if (batch && batch.total > 0) {
    summary = '全部处理完成'
  }

  return (
    <div>
      <div className={showTitle ? 'panel-head' : 'panel-head actions-only'}>
        {showTitle && <h3 className="panel-title">文档</h3>}
        <div className="panel-actions">
          <button
            type="button"
            className="ghost-btn"
            disabled={uploading || reindexBusy || reindexRunning || ragDisabled}
            onClick={() => setConfirming(true)}
          >
            {reindexRunning ? '正在重建…' : '重建索引'}
          </button>
          <button
            type="button"
            className="primary-btn"
            disabled={uploading || reindexRunning || ragDisabled}
            onClick={() => fileRef.current?.click()}
          >
            {uploading ? '正在上传…' : '上传文件'}
          </button>
          <button
            type="button"
            className="ghost-btn"
            disabled={uploading || ragDisabled}
            onClick={() => folderRef.current?.click()}
          >
            上传文件夹
          </button>
          <input
            ref={fileRef}
            type="file"
            multiple
            hidden
            accept=".md,.markdown,.txt,.pdf,.docx"
            onChange={(e) => upload(e.target.files)}
          />
          <input
            ref={folderRef}
            type="file"
            multiple
            hidden
            accept=".md,.markdown,.txt,.pdf,.docx"
            onChange={(e) => upload(e.target.files)}
          />
        </div>
      </div>

      {ragDisabled && (
        <div className="doc-reindex-banner warn">
          RAG 检索已关闭，文档上传、重试与重建索引已停用。
        </div>
      )}
      {reindexRunning && (
        <div className="doc-reindex-banner">
          正在重建索引：{doneCount}/{totalCount} 个文档已完成
          {failedCount > 0 ? `，${failedCount} 个失败` : ''}。期间检索不可用。
        </div>
      )}
      {rag?.needs_reindex && !reindexRunning && (
        <div className="doc-reindex-banner warn">
          当前检索配置与已建索引不一致，需要点击「重建索引」后才会生效。
        </div>
      )}
      {rag?.reindex_status === 'failed' && !reindexRunning && (
        <div className="doc-reindex-banner bad">
          上次重建失败：{rag.reindex_error || '请查看日志后重试'}
        </div>
      )}
      {reindexNote && <p className="doc-note">{reindexNote}</p>}

      <div className="doc-summary">
        <div className="doc-progress">
          <span className={batch && batch.processing > 0 ? 'doc-progress-text' : 'doc-progress-text muted'}>
            {summary}
          </span>
          {batch && batch.total > 0 && <span className="doc-bar"><span style={{ width: `${percent}%` }} /></span>}
        </div>
        <div className="doc-summary-right">
          <span className="doc-total">总文档数 {totalDone}</span>
          <button
            type="button"
            className="ghost-btn doc-fold"
            onClick={() => {
              setTreeOpen((open) => !open)
              setTreeKey((key) => key + 1)
            }}
          >
            {treeOpen ? '全部折叠' : '全部展开'}
          </button>
        </div>
      </div>

      {error && <p className="panel-error">{error}</p>}
      {note && <p className="doc-note">{note}</p>}

      {data === null ? (
        <p className="panel-hint">正在加载…</p>
      ) : data.documents.length === 0 ? (
        <p className="panel-hint">
          还没有文档。点击「上传文件」或「上传文件夹」开始，上传后会自动切分并向量化。
        </p>
      ) : (
        <TreeNodes
          key={treeKey}
          nodes={buildTree(data.documents)}
          retrying={retrying}
          onRetry={retry}
          onMenu={openDocMenu}
          disabled={ragDisabled}
          defaultOpen={treeOpen}
        />
      )}

      <p className="panel-hint" style={{ marginTop: 'var(--sp-4)' }}>
        支持 Markdown、TXT、PDF、Word。单个文件不超过 20 MB。
      </p>

      {confirming && (
        <div className="dialog-mask" onClick={() => setConfirming(false)}>
          <div
            className="dialog"
            role="dialog"
            aria-label="重建索引"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="dialog-head">
              <span>重建索引</span>
              <button
                type="button"
                className="dialog-close"
                onClick={() => setConfirming(false)}
                aria-label="关闭"
              >
                ×
              </button>
            </div>
            <div className="dialog-body">
              <p>
                {rag?.embedding_model
                  ? `将按当前向量模型（${rag.embedding_model}，${rag.embedding_dim ?? '—'} 维）和切片参数（${rag.chunk_size} / ${rag.chunk_overlap}）重新处理全部 ${totalCount} 个文档。`
                  : '还没有选择向量模型，请先在检索设置里添加并选择后再重建。'}
              </p>
              <p>重建会清空现有切片并逐篇重新向量化，期间检索不可用；原文件不会删除。</p>
            </div>
            <div className="dialog-foot">
              <button type="button" className="ghost-btn" onClick={() => setConfirming(false)}>
                取消
              </button>
              <button
                type="button"
                className="primary-btn"
                onClick={() => void startReindex()}
                disabled={reindexBusy}
              >
                {reindexBusy ? '正在启动…' : '开始重建'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 文档树在滚动容器里，菜单挂到 body 上，避免被裁剪 */}
      {menu &&
        createPortal(
          <div
            className="doc-menu"
            style={{ top: menu.top, right: menu.right }}
            onClick={(event) => event.stopPropagation()}
          >
            <button type="button" onClick={() => void exportTarget(menu)}>
              导出
            </button>
            <button
              type="button"
              className="danger"
              onClick={() => {
                setMenu(null)
                setDeleteError('')
                setDeleting(menu)
              }}
            >
              删除
            </button>
          </div>,
          document.body,
        )}

      {deleting && (
        <div
          className="dialog-mask"
          onClick={() => {
            if (!deleteBusy) setDeleting(null)
          }}
        >
          <div
            className="dialog"
            role="dialog"
            aria-label={deleting.kind === 'file' ? '删除文档' : '删除文件夹'}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="dialog-head">
              <span>{deleting.kind === 'file' ? '删除文档' : '删除文件夹'}</span>
              <button
                type="button"
                className="dialog-close"
                onClick={() => setDeleting(null)}
                aria-label="关闭"
              >
                ×
              </button>
            </div>
            <div className="dialog-body">
              <p>
                {deleting.kind === 'file'
                  ? `删除「${deleting.name}」？`
                  : `删除文件夹「${deleting.name}」及其中所有文件？`}
              </p>
              <p>只从文档列表移除，原文件会删除；向量库暂时保留，下次重建索引后才会彻底消失。</p>
              {deleteError && <p className="panel-error">{deleteError}</p>}
            </div>
            <div className="dialog-foot">
              <button
                type="button"
                className="ghost-btn"
                onClick={() => setDeleting(null)}
                disabled={deleteBusy}
              >
                取消
              </button>
              <button
                type="button"
                className="doc-danger"
                onClick={() => void removeTarget()}
                disabled={deleteBusy}
              >
                {deleteBusy ? '删除中…' : '删除'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function TreeNodes({
  nodes,
  retrying,
  onRetry,
  onMenu,
  disabled,
  defaultOpen,
}: {
  nodes: TreeNode[]
  retrying: number | null
  onRetry: (id: number) => void
  onMenu: (event: React.MouseEvent<HTMLButtonElement>, target: DocTarget) => void
  disabled: boolean
  defaultOpen: boolean
}) {
  return (
    <ul className="doc-tree">
      {nodes.map((node) =>
        node.doc ? (
          <li key={`file-${node.doc.id}`} className="doc-file">
            <span className="doc-name" title={node.doc.rel_path}>
              {node.name}
            </span>
            <DocState
              doc={node.doc}
              retrying={retrying}
              onRetry={onRetry}
              disabled={disabled}
            />
            <button
              type="button"
              className="doc-more"
              title="更多操作"
              aria-label="更多操作"
              disabled={disabled}
              onClick={(event) =>
                onMenu(event, {
                  kind: 'file',
                  id: node.doc?.id,
                  path: node.doc?.rel_path ?? '',
                  name: node.doc?.filename ?? node.name,
                })
              }
            >
              ⋯
            </button>
          </li>
        ) : (
          <li key={`folder-${node.name}`} className="doc-folder">
            <details open={defaultOpen}>
              <summary>
                <span className="doc-folder-name">{node.name}</span>
                <span className="doc-count">{countFiles(node)} 个文件</span>
                <button
                  type="button"
                  className="doc-more"
                  title="更多操作"
                  aria-label="更多操作"
                  disabled={disabled}
                  onClick={(event) =>
                    onMenu(event, { kind: 'folder', path: node.path, name: node.name })
                  }
                >
                  ⋯
                </button>
              </summary>
              <TreeNodes
                nodes={node.children}
                retrying={retrying}
                onRetry={onRetry}
                onMenu={onMenu}
                disabled={disabled}
                defaultOpen={defaultOpen}
              />
            </details>
          </li>
        ),
      )}
    </ul>
  )
}

function DocState({
  doc,
  retrying,
  onRetry,
  disabled,
}: {
  doc: DocItem
  retrying: number | null
  onRetry: (id: number) => void
  disabled: boolean
}) {
  if (doc.status === 'done') {
    return <span className="doc-chip done">已完成 · {doc.chunk_count} 块</span>
  }
  if (doc.status === 'processing') {
    return <span className="doc-chip processing">处理中</span>
  }
  if (doc.status === 'failed') {
    return (
      <span className="doc-fail">
        <span className="doc-chip failed">失败</span>
        {doc.error && (
          <span className="doc-error" title={doc.error}>
            {doc.error}
          </span>
        )}
        <button
          type="button"
          className="doc-retry"
          disabled={disabled || retrying === doc.id}
          onClick={() => onRetry(doc.id)}
        >
          {retrying === doc.id ? '重试中…' : '重试'}
        </button>
      </span>
    )
  }
  return <span className="doc-chip pending">排队中</span>
}
