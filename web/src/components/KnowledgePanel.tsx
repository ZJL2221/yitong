import { useState } from 'react'
import DocsPanel from './DocsPanel'
import RetrievalPanel from './RetrievalPanel'

type Mode = 'retrieval' | 'docs'

/** 把「文档检索设置」和「文档」合并成一个面板，用横向切换。 */
export default function KnowledgePanel() {
  const [mode, setMode] = useState<Mode>('retrieval')

  return (
    <div>
      <div className="seg panel-subtabs">
        <button
          type="button"
          className={mode === 'retrieval' ? 'on' : ''}
          onClick={() => setMode('retrieval')}
        >
          文档检索设置
        </button>
        <button
          type="button"
          className={mode === 'docs' ? 'on' : ''}
          onClick={() => setMode('docs')}
        >
          文档
        </button>
      </div>

      {mode === 'retrieval' ? <RetrievalPanel showTitle={false} /> : <DocsPanel showTitle={false} />}
    </div>
  )
}
