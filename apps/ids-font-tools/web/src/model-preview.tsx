import { useEffect, useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { IDSRenderer } from './components/IDSRenderer'
import { loadGlyphDB, type GlyphDB } from './core/glyphStore'
import type { FallbackLookup } from './core/layout'
import { registerGujiFonts } from './core/gujiFont'
import './index.css'
import './model-preview.css'

type SplitKey = 'page_holdout' | 'codepoint_holdout'
type FilterKey = 'all' | 'hit' | 'miss'

interface Metrics {
  samples: number
  candidate_count: number
  top1_hit: number
  top5_hit: number
  mean_reciprocal_rank: number
}

interface Prediction {
  ids: string
  cosine_similarity: number
}

interface Sample {
  sample_id: string
  image: string
  codepoint: string
  character: string
  page: number
  target_ids: string[]
  predictions: Prediction[]
  hit_top1: boolean
  hit_top5: boolean
  target_rank: number | null
}

interface PreviewData {
  schema: string
  experiment: {
    name: string
    selected_epoch: number
    candidate_count: number
    image_size: number
    embedding_dim: number
    weak_label_caveat: string
  }
  metrics: Record<SplitKey, Metrics>
  samples: Record<SplitKey, Sample[]>
}

const SPLITS: { key: SplitKey; label: string; description: string }[] = [
  { key: 'page_holdout', label: '按页留出', description: '同字异页' },
  { key: 'codepoint_holdout', label: '按码位留出', description: '未见字码位' },
]
const PAGE_SIZE = 12
const percent = (value: number) => `${(value * 100).toFixed(1)}%`

function ModelPreview() {
  const [data, setData] = useState<PreviewData | null>(null)
  const [db, setDb] = useState<GlyphDB | null>(null)
  const [fallback, setFallback] = useState<FallbackLookup>()
  const [error, setError] = useState<string | null>(null)
  const [split, setSplit] = useState<SplitKey>('page_holdout')
  const [filter, setFilter] = useState<FilterKey>('all')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(0)

  useEffect(() => {
    registerGujiFonts()
    loadGlyphDB().then(setDb).catch((reason: unknown) => setError(String(reason)))
    fetch(`${import.meta.env.BASE_URL}model-preview/predictions.json`)
      .then((response) => {
        if (!response.ok) throw new Error(`预测样例加载失败: ${response.status}`)
        return response.json() as Promise<PreviewData>
      })
      .then(setData)
      .catch((reason: unknown) => setError(String(reason)))
    fetch(`${import.meta.env.BASE_URL}chise-fallback.json`)
      .then((response) => (response.ok ? response.json() as Promise<Record<string, string>> : null))
      .then((map) => {
        if (map) setFallback(() => (char: string) => map[char.codePointAt(0)!.toString(16).toUpperCase()] ?? null)
      })
      .catch(() => undefined)
  }, [])

  const rows = useMemo(() => {
    if (!data) return []
    const normalizedQuery = query.trim().toLocaleLowerCase()
    return data.samples[split].filter((sample) => {
      if (filter === 'hit' && !sample.hit_top1) return false
      if (filter === 'miss' && sample.hit_top1) return false
      if (!normalizedQuery) return true
      const haystack = [sample.character, sample.codepoint, String(sample.page), ...sample.target_ids,
        ...sample.predictions.map((prediction) => prediction.ids)].join(' ').toLocaleLowerCase()
      return haystack.includes(normalizedQuery)
    })
  }, [data, filter, query, split])

  useEffect(() => setPage(0), [filter, query, split])

  const pageCount = Math.ceil(rows.length / PAGE_SIZE)
  const visibleRows = rows.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE)
  const metrics = data?.metrics[split]
  const sampleHitCount = data?.samples[split].filter((sample) => sample.hit_top1).length ?? 0

  if (error) return <main className="model-preview-page"><p className="load-error">{error}</p></main>

  return (
    <main className="model-preview-page">
      <header className="model-preview-header">
        <div>
          <a className="back-link" href="./">IDS 合字工坊</a>
          <h1>单字图像 → IDS 检索</h1>
          <p>第 {data?.experiment.selected_epoch ?? 20} 轮检查点 · DenseNet121 + IDS Transformer · 113,901 个候选结构</p>
        </div>
        <div className="checkpoint-tag">{data?.experiment.name ?? '加载实验记录…'}</div>
      </header>

      {data && metrics ? (
        <>
          <section className="metric-strip" aria-label="当前留出集评估指标">
            <Metric label="Top-1" value={percent(metrics.top1_hit)} detail={`${metrics.samples.toLocaleString()} 个样本`} />
            <Metric label="Top-5" value={percent(metrics.top5_hit)} detail={`${metrics.candidate_count.toLocaleString()} 个候选`} />
            <Metric label="MRR" value={metrics.mean_reciprocal_rank.toFixed(3)} detail="倒数排名均值" />
            <Metric label="样例命中" value={`${sampleHitCount}/${data.samples[split].length}`} detail="按弱标签分层抽样" />
          </section>

          <nav className="split-tabs" aria-label="评估划分">
            {SPLITS.map(({ key, label, description }) => (
              <button key={key} className={split === key ? 'active' : ''} aria-pressed={split === key}
                onClick={() => setSplit(key)}>
                <span>{label}</span><small>{description}</small>
              </button>
            ))}
          </nav>

          <section className="prediction-controls" aria-label="筛选预测样例">
            <div className="filter-tabs" role="group" aria-label="按弱标签命中筛选">
              {([
                ['all', '全部'], ['hit', 'Top-1 命中'], ['miss', 'Top-1 未命中'],
              ] as [FilterKey, string][]).map(([key, label]) => (
                <button key={key} className={filter === key ? 'active' : ''} aria-pressed={filter === key}
                  onClick={() => setFilter(key)}>{label}</button>
              ))}
            </div>
            <label className="search-box">
              <span>搜索字符、码位、页码或 IDS</span>
              <input type="search" value={query} onChange={(event) => setQuery(event.target.value)}
                placeholder="如 U+6587 或 ⿱亠乂" />
            </label>
            <span className="result-count">{rows.length} 条样例</span>
          </section>

          <section className="prediction-list" aria-label="模型预测样例">
            <div className="prediction-list-heading">
              <span>扫描裁片</span><span>模型 Top-5 候选</span><span>评估参考 IDS</span>
            </div>
            {visibleRows.map((sample) => <PredictionRow key={sample.sample_id} sample={sample} db={db} fallback={fallback} />)}
            {visibleRows.length === 0 ? <p className="empty-state">没有符合条件的样例</p> : null}
          </section>

          <footer className="preview-footer">
            <span>第 {page + 1} / {Math.max(1, pageCount)} 页</span>
            <div className="pagination">
              <button aria-label="上一页" disabled={page === 0} onClick={() => setPage((current) => Math.max(0, current - 1))}>上一页</button>
              <button aria-label="下一页" disabled={page + 1 >= pageCount} onClick={() => setPage((current) => Math.min(pageCount - 1, current + 1))}>下一页</button>
            </div>
          </footer>

          <p className="weak-label-note">预测与当前 IDS 弱标签一致，不等同于人工核验结果。检查点按这些留出指标选择；相似度为图像与 IDS 向量的余弦相似度，不是概率。</p>
        </>
      ) : <p className="loading-state">正在加载模型样例…</p>}
    </main>
  )
}

function Metric({ label, value, detail }: { label: string; value: string; detail: string }) {
  return <div className="metric-item"><span>{label}</span><strong>{value}</strong><small>{detail}</small></div>
}

function PredictionRow({ sample, db, fallback }: { sample: Sample; db: GlyphDB | null; fallback?: FallbackLookup }) {
  const status = sample.hit_top1 ? 'Top-1 命中弱标签' : sample.hit_top5 ? 'Top-1 未中 · Top-5 命中' : '未命中弱标签'
  return (
    <article className={`prediction-row ${sample.hit_top1 ? 'is-hit' : 'is-miss'}`}>
      <div className="sample-source">
        <img src={`${import.meta.env.BASE_URL.replace(/\/$/, '')}${sample.image}`} alt={`第 ${sample.page} 页裁片 ${sample.character}`} loading="lazy" />
        <div className="sample-identity">
          <strong>{sample.character}</strong>
          <span>{sample.codepoint}</span>
          <span>第 {sample.page} 页</span>
          <span className={`sample-status ${sample.hit_top1 ? 'hit' : sample.hit_top5 ? 'near' : 'miss'}`}>{status}</span>
        </div>
      </div>

      <div className="candidate-list">
        {sample.predictions.map((prediction, index) => {
          const matches = sample.target_ids.includes(prediction.ids)
          return (
            <div className={`candidate-row ${index === 0 ? 'candidate-primary' : ''} ${matches ? 'matches-target' : ''}`} key={`${index}-${prediction.ids}`}>
              <span className="candidate-rank">{index + 1}</span>
              {db ? <IDSRenderer ids={prediction.ids} db={db} fallback={fallback} size={32} className="candidate-tree" /> : <span className="tree-placeholder" />}
              <code>{prediction.ids}</code>
              <span className="similarity" title="图像与 IDS 嵌入向量的余弦相似度">{prediction.cosine_similarity.toFixed(3)}</span>
            </div>
          )
        })}
      </div>

      <div className="target-list">
        {sample.target_ids.map((ids, index) => (
          <div className="target-row" key={`${index}-${ids}`}>
            {db ? <IDSRenderer ids={ids} db={db} fallback={fallback} size={32} className="target-tree" /> : <span className="tree-placeholder" />}
            <code>{ids}</code>
          </div>
        ))}
        {sample.target_rank != null && sample.target_rank > 5 ? <span className="target-rank">最佳参考排名 {sample.target_rank}</span> : null}
      </div>
    </article>
  )
}

createRoot(document.getElementById('root')!).render(<ModelPreview />)
