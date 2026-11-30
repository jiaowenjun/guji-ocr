import { useEffect, useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { IDSRenderer } from './components/IDSRenderer'
import { loadGlyphDB, type GlyphDB } from './core/glyphStore'
import { registerGujiFonts } from './core/gujiFont'
import './index.css'
import './planef-preview.css'

interface Metrics { samples: number; top1: number; top5: number; token_edit: number; raw_valid: number }
interface Dataset { key: string; label: string; split: string; backbone: string; epoch: number; samples: number; metrics: Record<string, Metrics> | null; equivalence?: { samples: number; top1: number; top5: number } | null }
interface Manifest {
  schema: string; version: string; asset_base: string; stage: string; exported_at: string
  selected_run: string | null; planef_target_count: number; datasets: Dataset[]
  models: { run_name: string; backbone: string; epoch: number; validation: Record<string, Metrics>; training_state: { state: string; epoch: number } }[]
}
interface IndexRow { sample_id: string; codepoint: string; search: string; hit: boolean | null; hit_equiv?: boolean | null; hit5_equiv?: boolean | null; known: boolean | null; shard: number; score: number | null }
interface PredictionRow {
  sample_id: string; codepoint: string; image: string; references: string[]
  hit_top1: boolean | null; hit_top5: boolean | null; known_leaves: boolean | null
  hit_top1_equiv?: boolean | null; hit_top5_equiv?: boolean | null; equiv_rank?: number | null
  candidates: { ids: string; rank_score: number; log_probability: number }[]
}
const DATA_ROOT = `${import.meta.env.BASE_URL}planef-preview-data/`
const PAGE_SIZE = 12
const percentage = (value: number) => `${(value * 100).toFixed(2)}%`
async function fetchJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal })
  if (!response.ok) throw new Error(`数据暂不可用（${response.status}），请稍后刷新。`)
  return response.json() as Promise<T>
}

const EQUIV_TITLE = '候选与参考只差某个构件按兜底拆解式展开（如 𠈇 = ⿰亻㐁），单独统计，不计入严格命中'
function hitStatus(row: PredictionRow): { className: string; text: string; title?: string } {
  if (row.hit_top1 === null) return { className: 'pf-pending', text: '待确认' }
  if (row.hit_top1) return { className: 'pf-hit', text: 'Top-1 命中参考' }
  if (row.hit_top1_equiv) return { className: 'pf-equiv', text: 'Top-1 等价命中', title: EQUIV_TITLE }
  if (row.hit_top5) return { className: 'pf-miss', text: 'Top-5 命中参考' }
  if (row.hit_top5_equiv) return { className: 'pf-equiv', text: `Top-5 等价命中（第 ${row.equiv_rank ?? '?'} 候选）`, title: EQUIV_TITLE }
  return { className: 'pf-miss', text: '未命中参考' }
}

function Preview() {
  const [manifest, setManifest] = useState<Manifest | null>(null)
  const [datasetKey, setDatasetKey] = useState('')
  const [index, setIndex] = useState<IndexRow[]>([])
  const [rows, setRows] = useState<PredictionRow[]>([])
  const [db, setDb] = useState<GlyphDB | null>(null)
  const [error, setError] = useState('')
  const [glyphError, setGlyphError] = useState(false)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [sort, setSort] = useState('codepoint')
  const [page, setPage] = useState(0)
  const [loading, setLoading] = useState(true)
  const [copied, setCopied] = useState('')
  const dataset = manifest?.datasets.find((item) => item.key === datasetKey)
  const assetBase = manifest ? DATA_ROOT + manifest.asset_base : ''

  useEffect(() => {
    const controller = new AbortController()
    registerGujiFonts()
    loadGlyphDB().then(setDb).catch(() => setGlyphError(true))
    fetchJson<Manifest>(DATA_ROOT + 'manifest.json', controller.signal).then((data) => {
      if (data.schema !== 'guji-font-ids-preview/1') throw new Error('预测数据版本不受支持。')
      setManifest(data)
      setDatasetKey(data.datasets[0]?.key ?? '')
    }).catch((reason: Error) => { if (reason.name !== 'AbortError') setError(reason.message) })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!datasetKey || !assetBase) return
    const controller = new AbortController()
    setLoading(true); setError(''); setIndex([]); setRows([])
    fetchJson<IndexRow[]>(`${assetBase}${datasetKey}/index.json`, controller.signal)
      .then(setIndex)
      .catch((reason: Error) => { if (reason.name !== 'AbortError') setError(reason.message) })
    return () => controller.abort()
  }, [assetBase, datasetKey])

  const matches = useMemo(() => {
    const normalized = query.trim().toLowerCase()
    const result = index.filter((item) =>
      (!normalized || item.search.toLowerCase().includes(normalized))
      && (filter === 'all' || (filter === 'hit' && item.hit === true)
        || (filter === 'miss' && item.hit === false) || (filter === 'unknown' && item.known === false)
        || (filter === 'equiv' && item.hit === false && item.hit_equiv === true)
        || (filter === 'equiv5' && item.hit === false && item.hit_equiv === false && item.hit5_equiv === true)))
    if (sort === 'score') result.sort((a, b) => (a.score ?? -Infinity) - (b.score ?? -Infinity))
    return result
  }, [index, query, filter, sort])
  const pageCount = Math.max(1, Math.ceil(matches.length / PAGE_SIZE))
  const safePage = Math.min(page, pageCount - 1)
  const visible = useMemo(() => matches.slice(safePage * PAGE_SIZE, (safePage + 1) * PAGE_SIZE), [matches, safePage])

  useEffect(() => {
    if (!datasetKey || !assetBase) return
    const controller = new AbortController()
    setRows([])
    if (!visible.length) { if (index.length) setLoading(false); return () => controller.abort() }
    setLoading(true)
    const shards = [...new Set(visible.map((item) => item.shard))]
    Promise.all(shards.map((shard) => fetchJson<PredictionRow[]>(`${assetBase}${datasetKey}/${shard}.json`, controller.signal)))
      .then((parts) => {
        const byId = new Map(parts.flat().map((row) => [row.sample_id, row]))
        const selected = visible.map((item) => byId.get(item.sample_id))
        if (selected.some((row) => !row)) throw new Error('预测分页不完整，请刷新。')
        setRows(selected as PredictionRow[]); setLoading(false)
      }).catch((reason: Error) => { if (reason.name !== 'AbortError') { setError(reason.message); setLoading(false) } })
    return () => controller.abort()
  }, [assetBase, datasetKey, visible, index.length])

  function chooseDataset(key: string) { setDatasetKey(key); setFilter('all'); setPage(0) }
  async function copy(ids: string) {
    try { await navigator.clipboard.writeText(ids); setCopied(ids) }
    catch { setCopied('复制失败，请选择 IDS 文本复制') }
  }
  const isPlaneF = dataset?.split === 'planef'
  const metrics = dataset?.metrics

  return <main className="pf-page">
    <header className="pf-header">
      <div><a href="./">IDS 合字工坊</a><h1>小字字体 → IDS</h1>
        <p>保留构件位置，生成新的拆字组合。</p></div>
      <a className="pf-secondary-link" href="./model-preview.html">历史扫描检索实验 ↗</a>
    </header>
    {error ? <p role="alert" className="pf-error">{error}</p> : null}
    {manifest ? <>
      <section className="pf-overview" aria-label="模型验证结果">
        {manifest.models.map((model) => <div key={model.run_name} className="pf-model">
          <div className="pf-model-name">{model.backbone}<span>第 {model.epoch} 轮最佳检查点</span></div>
          <strong>{percentage(model.validation.all.top1)}</strong><span>完整验证集 Top-1</span>
          <small>Top-5 {percentage(model.validation.all.top5)} · 已见构件 Top-1 {percentage(model.validation.known_leaves.top1)}</small>
        </div>)}
        <div className="pf-model pf-target">
          <div className="pf-model-name">Plane F<span>{manifest.stage === 'completed' ? '候选已生成' : '等待训练结束'}</span></div>
          <strong>{manifest.planef_target_count.toLocaleString()}</strong><span>无标签字形</span>
          <small>{manifest.stage === 'completed' ? '没有全平面真值，不计算准确率' : '当前展示验证快照，尚无 Plane F 批量结果'}</small>
        </div>
      </section>
      <div className="pf-meta">
        <span>{manifest.stage === 'completed' ? `验证集选模：${manifest.selected_run}` : '训练快照 · 仍在训练，结果并非最终比较'}</span>
        <span>导出于 {new Date(manifest.exported_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })}（北京时间）</span>
      </div>
      <nav className="pf-tabs" aria-label="预测数据集">
        {manifest.datasets.map((item) => <button key={item.key} aria-pressed={datasetKey === item.key}
          className={datasetKey === item.key ? 'active' : ''} onClick={() => chooseDataset(item.key)}>{item.label}</button>)}
      </nav>
      {dataset ? <>
        <div className="pf-context">
          <span>{dataset.backbone} · 第 {dataset.epoch} 轮 · {dataset.samples.toLocaleString()} 个字形</span>
          <span>{metrics ? `Top-1 ${percentage(metrics.all.top1)} / Top-5 ${percentage(metrics.all.top5)}${dataset.equivalence ? ` · 等价口径 Top-1 ${percentage(dataset.equivalence.top1)} / Top-5 ${percentage(dataset.equivalence.top5)}` : ''}` : '自动生成候选 · 尚未确认'}</span>
        </div>
        <section className="pf-controls" aria-label="筛选字形">
          <label className="pf-search">字符、码位或候选 IDS
            <input type="search" placeholder={isPlaneF ? '如 F1CDC、⿱ 或 木' : '如 U+3439、⿰亻气'} value={query}
              onChange={(event) => { setQuery(event.target.value); setPage(0) }} /></label>
          {!isPlaneF ? <label>参考命中<select value={filter} onChange={(event) => { setFilter(event.target.value); setPage(0) }}>
            <option value="all">全部</option><option value="hit">Top-1 命中</option><option value="miss">Top-1 未命中</option>
            <option value="unknown">含未见构件</option>
            {dataset?.equivalence ? <><option value="equiv">Top-1 等价命中（严格未中）</option><option value="equiv5">Top-1 未中 · Top-5 内等价命中</option></> : null}</select></label> : null}
          <label>排序<select value={sort} onChange={(event) => { setSort(event.target.value); setPage(0) }}>
            <option value="codepoint">按码位</option><option value="score">生成分数从低到高</option></select></label>
          <span className="pf-count">{matches.length.toLocaleString()} 条结果</span>
        </section>
        <p className="pf-note">{isPlaneF ? '字形来自冻结字体渲染；每个字保留最多 5 个候选，不自动写入 PUA 映射。' : '参考 IDS 来自字典，允许多种拆法；命中不等同于人工确认字体构形。'}
          {' '}生成分数用于候选排序，不是正确概率。拼合图仅作结构示意。{dataset.equivalence ? ' 「等价命中」指候选与参考只差某个构件按兜底拆解式展开（如 𠈇 = ⿰亻㐁），单独统计，不改变严格命中指标。' : ''}</p>
        {glyphError ? <p className="pf-note">构件图形库未加载，仍可查看源字形与完整 IDS 文本。</p> : null}
        <div className="pf-list-header"><span>字体原图</span><span>生成 Top-5 · 结构示意</span><span>{isPlaneF ? '结果状态' : '参考 IDS'}</span></div>
        <section aria-label="字体预测结果" aria-busy={loading} className="pf-list">
          {loading ? <p className="pf-empty" role="status">正在加载字形…</p> : rows.length === 0 ? <p className="pf-empty">没有符合条件的字形。</p> : rows.map((row) =>
            <article className="pf-row" key={`${datasetKey}-${row.sample_id}`}>
              <div className="pf-source"><img src={assetBase + row.image} width="104" height="104" alt={`${row.codepoint} 字体原图`} loading="lazy" />
                <div><strong>{row.codepoint}</strong><small>{isPlaneF ? 'Plane F' : '已知平面留出字形'}</small>
                  <span className={hitStatus(row).className} title={hitStatus(row).title}>
                    {hitStatus(row).text}</span></div></div>
              <ol className="pf-candidates">{row.candidates.map((candidate, rank) => <li key={candidate.ids}>
                <span className="pf-rank">{rank + 1}</span>
                {db ? <IDSRenderer ids={candidate.ids} db={db} size={40} /> : <span className="pf-placeholder" />}
                <span className="pf-ids-cell"><button className="pf-ids" onClick={() => void copy(candidate.ids)} title="复制 IDS">{candidate.ids}</button>
                  {row.equiv_rank === rank + 1 && !row.references.includes(candidate.ids) ? <span className="pf-equiv-tag" title={EQUIV_TITLE}>等价</span> : null}</span>
                <span className="pf-score" title="长度归一化生成分数，不是概率">{candidate.rank_score.toFixed(3)}</span>
              </li>)}</ol>
              <div className="pf-references">{row.references.length ? row.references.map((reference) => <div key={reference}>
                {db ? <IDSRenderer ids={reference} db={db} size={36} /> : null}<code>{reference}</code></div>)
                : <><span>暂无参考 IDS</span><small>保留候选，供比较与后续确认。</small></>}
              </div>
            </article>)}
        </section>
        <footer className="pf-pagination"><span>第 {safePage + 1} / {pageCount} 页</span>
          <div><button disabled={safePage === 0} onClick={() => setPage(safePage - 1)}>上一页</button>
            <button disabled={safePage + 1 >= pageCount} onClick={() => setPage(safePage + 1)}>下一页</button></div></footer>
        <div className="pf-copy-status" role="status">{copied ? (copied.startsWith('复制失败') ? copied : `已复制 ${copied}`) : ''}</div>
      </> : null}
    </> : !error ? <p className="pf-empty">正在加载字体模型结果…</p> : null}
  </main>
}

createRoot(document.getElementById('root')!).render(<Preview />)
