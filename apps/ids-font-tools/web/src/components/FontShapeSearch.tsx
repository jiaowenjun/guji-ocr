import { useEffect, useRef, useState } from 'react'
import { decodeBytes, downloadCandidate, type ComposeResult } from '../core/fontCompose'
import { searchBinding, searchRequest, summaryLabel, type Decision, type SearchJob } from '../core/fontSearch'

interface Props {
  ids: string
  result?: ComposeResult
  disabled?: boolean
  checkpointA?: string | null
  onCheckpointA?: (id: string | null, sameFound: boolean) => void
}

export function FontShapeSearch({ ids, result, disabled, checkpointA, onCheckpointA }: Props) {
  const checkpoint = result ? 'B' : 'A'
  const glyph = result ? String((result.recipe.approved_glyph as { compiled_sha256: string }).compiled_sha256) : undefined
  const binding = searchBinding(ids, checkpoint, glyph, result?.source_fonts)
  const [job, setJob] = useState<SearchJob | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [screenshot, setScreenshot] = useState('')
  const [imageName, setImageName] = useState('')
  const [donors, setDonors] = useState('')
  const [index, setIndex] = useState(0)
  const [reviewer, setReviewer] = useState('')
  const [note, setNote] = useState('')
  const [savedInput, setSavedInput] = useState('')
  const current = useRef(binding)
  current.current = binding
  const callback = useRef(onCheckpointA)
  callback.current = onCheckpointA
  const live = useRef(true)
  const requestVersion = useRef(0)
  const imageVersion = useRef(0)
  useEffect(() => { live.current = true; return () => { live.current = false } }, [])
  const storageKey = `guji-shape-search:${binding}`
  const inputKey = JSON.stringify([screenshot, donors])
  const inputChanged = checkpoint === 'A' && !!job && !!savedInput &&
    (savedInput === '__restored__' ? !!screenshot || !!donors : savedInput !== inputKey)

  useEffect(() => {
    ++imageVersion.current
    setJob(null); setError(''); setIndex(0); setScreenshot(''); setImageName(''); setDonors(''); setSavedInput('')
    callback.current?.(null, false)
    let cancelled = false
    const version = ++requestVersion.current
    const id = localStorage.getItem(storageKey)
    if (id) searchRequest<SearchJob>(`/${id}`).then(next => {
      if (!cancelled && current.current === binding && requestVersion.current === version) {
        setJob(next); setSavedInput('__restored__')
      }
    }).catch(e => { if (!cancelled) setError(String(e).replace(/^Error: /, '')) })
    return () => { cancelled = true }
  }, [binding, storageKey])

  useEffect(() => {
    if (!job || !['queued', 'running'].includes(job.state)) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => {
      try {
        const next = await searchRequest<SearchJob>(`/${job.job_id}`)
        if (cancelled || current.current !== binding) return
        setJob(next)
        if (next.state === 'queued' || next.state === 'running') timer = setTimeout(poll, 2500)
      } catch (e) { if (!cancelled) setError(String(e).replace(/^Error: /, '')) }
    }
    timer = setTimeout(poll, 1500)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [job?.job_id, job?.state, binding])

  useEffect(() => {
    if (checkpoint === 'A') callback.current?.(
      !inputChanged && !error && job?.state === 'complete' ? job.job_id : null,
      !inputChanged && job?.summary?.state === 'same-form-found')
  }, [job, checkpoint, error, inputChanged])

  const candidates = job?.search?.candidates ?? []
  const candidate = candidates[index]
  const previous = candidate ? job?.reviews?.decisions[candidate.key] : undefined
  useEffect(() => { setNote(previous?.note ?? '') }, [job?.job_id, candidate?.key, previous?.note])
  const running = job?.state === 'queued' || job?.state === 'running'

  async function loadImage(file?: File) {
    if (!file) return
    const token = binding
    const version = ++imageVersion.current
    setScreenshot(''); setImageName('')
    setError('')
    if (file.size > 4_000_000) { setError('截图最大 4MB，请裁出单字后重试'); return }
    const reader = new FileReader()
    reader.onload = () => {
      if (live.current && current.current === token && imageVersion.current === version) {
        setScreenshot(String(reader.result).split(',')[1]); setImageName(file.name)
      }
    }
    reader.onerror = () => {
      if (live.current && current.current === token && imageVersion.current === version) setError('无法读取截图')
    }
    reader.readAsDataURL(file)
  }

  async function start() {
    const token = binding
    ++requestVersion.current
    setBusy(true); setError('')
    const body = result ? {
      checkpoint, composition: result.request, expected_glyph: glyph,
      expected_fonts: result.source_fonts, candidate_generated_at: result.generated_at,
      checkpoint_a: checkpointA || undefined,
    } : { checkpoint, ids, screenshot, donors }
    try {
      const next = await searchRequest<SearchJob>('', body)
      localStorage.setItem(storageKey, next.job_id)
      if (live.current && current.current === token) {
        setJob(next); setIndex(0); setSavedInput(inputKey)
      }
    } catch (e) { if (live.current && current.current === token) setError(String(e).replace(/^Error: /, '')) }
    finally { if (live.current) setBusy(false) }
  }

  async function refresh() {
    if (!job) return
    const token = binding
    const version = requestVersion.current
    setError('')
    try {
      const next = await searchRequest<SearchJob>(`/${job.job_id}`)
      if (live.current && current.current === token && requestVersion.current === version) setJob(next)
    } catch (e) {
      if (live.current && current.current === token && requestVersion.current === version) setError(String(e).replace(/^Error: /, ''))
    }
  }

  async function decide(decision: Decision) {
    if (!job?.reviews || !candidate) return
    const token = binding
    setBusy(true); setError('')
    try {
      const update = await searchRequest<Pick<SearchJob, 'reviews' | 'summary'>>(`/${job.job_id}/review`, {
        revision: job.reviews.revision, candidate: candidate.key, decision, note, reviewer,
      })
      if (live.current && current.current === token) setJob({ ...job, ...update })
    } catch (e) { if (live.current && current.current === token) setError(String(e).replace(/^Error: /, '')) }
    finally { if (live.current) setBusy(false) }
  }

  async function download() {
    if (!job) return
    setBusy(true); setError('')
    try {
      const data = await searchRequest<{ archive: string }>(`/${job.job_id}/export`, {})
      downloadCandidate(`font-search-${checkpoint}-${job.job_id}.zip`, decodeBytes(data.archive), 'application/zip')
    } catch (e) { if (live.current) setError(String(e).replace(/^Error: /, '')) }
    finally { if (live.current) setBusy(false) }
  }

  return <section className="shape-search" aria-label={`同形字搜索 ${checkpoint}`}>
    <h4>{checkpoint === 'A' ? '① 构字前查重' : '② 粗组合查重'}</h4>
    <p className="hint">{checkpoint === 'A'
      ? '先用单字截图和已指定的供体搜索 plane F，每个查询取前 5 名。再生成粗组合，进行第二次搜索。'
      : '用当前粗组合搜索 plane0、plane2、plane F，每份字体取前 20 名。请在精调布局前完成。'}</p>
    {!result && <div className="shape-inputs">
      <label>单字截图 <input aria-label="查重单字截图" type="file" accept="image/png,image/jpeg,image/webp" disabled={running || busy}
        onChange={e => void loadImage(e.target.files?.[0])} /></label>
      <label>指定供体（可选）<input aria-label="查重供体" value={donors} maxLength={16} disabled={running || busy}
        onChange={e => setDonors(e.target.value.replace(/\s/g, ''))} placeholder="如 䝭飼" /></label>
      {imageName && <span className="hint">{imageName}</span>}
    </div>}
    <div className="chip-row">
      <button className="primary" disabled={busy || running || disabled || (!result && !screenshot)} onClick={start}>
        {running ? '正在搜索…' : job ? '重新搜索' : `开始${checkpoint === 'A' ? '构字前' : '粗组合'}查重`}
      </button>
      {job && <button className="chip" onClick={refresh} disabled={busy}>刷新搜索状态</button>}
      {job?.state === 'complete' && <button className="chip" onClick={download} disabled={busy || disabled || inputChanged}>下载含复核记录的证据包</button>}
    </div>
    {inputChanged && <p className="authoring-error">查询输入已修改，请重新搜索；以下为上次结果。</p>}
    {running && <p role="status" className="hint">{job.message} · 已完成 {job.completed_fonts?.length ?? 0}/{job.total_fonts ?? (checkpoint === 'A' ? 1 : 3)} 份字体。首次全量搜索通常需要数分钟；可离开此页，任务会继续保存结果。</p>}
    {job?.state === 'failed' && <p role="alert" className="authoring-error">搜索失败：{job.message}</p>}
    {error && <p role="alert" className="authoring-error">{error}</p>}
    {job?.search && job.summary && <>
      <div className="shape-summary">
        <strong>{summaryLabel[job.summary.state]}</strong>
        <span>{job.summary.reviewed}/{job.summary.total} 项已复核</span>
        <span className="hint">{job.search.fonts.map(f => `${f.font}：${f.swept.toLocaleString()} 字形`).join(' · ')}</span>
      </div>
      {checkpoint === 'B' && <p className="hint">{job.search.checkpoint_a?.job_id
        ? '已关联构字前检查点 A；导出时会包含其最新复核记录。'
        : '尚未关联构字前检查点 A，本次粗组合搜索不能替代它。'}</p>}
      {job.summary.same.length > 0 && <p className="authoring-error">已记录同形候选。先决定采用现成码位或另开项目字位，停止新增补录。</p>}
      {candidate && <>
        <div className="shape-navigation">
          <button className="chip" disabled={index === 0 || busy} onClick={() => setIndex(index-1)}>上一个</button>
          <select aria-label={`检查点${checkpoint}候选`} value={index} disabled={busy} onChange={e => setIndex(Number(e.target.value))}>
            {candidates.map((c, i) => <option key={c.key} value={i}>{job.reviews?.decisions[c.key] ? '✓ ' : ''}{i+1}. {c.font} · {c.query} · #{c.rank} {c.cp}</option>)}
          </select>
          <button className="chip" disabled={index === candidates.length-1 || busy} onClick={() => setIndex(index+1)}>下一个</button>
        </div>
        <p className="hint">{candidate.font} · {candidate.cp} · 第 {candidate.rank} 名 · 距离 {candidate.score}（只表示排序）</p>
        <div className="shape-comparison">
          <figure><img src={job.search.queries.find(q => q.name === candidate.query)?.image_url} alt="查询字形放大图" /><figcaption>查询字形 · {candidate.query}</figcaption></figure>
          <figure><img src={candidate.image_url} alt={`${candidate.cp} 字体候选放大图`} /><figcaption>{candidate.font} · {candidate.cp}</figcaption></figure>
        </div>
        <div className="shape-review">
          <label>复核人<input aria-label={`检查点${checkpoint}复核人`} value={reviewer} onChange={e => setReviewer(e.target.value)} maxLength={80} /></label>
          <label>部件对照说明<textarea aria-label={`检查点${checkpoint}对照说明`} value={note} onChange={e => setNote(e.target.value)} maxLength={1200} placeholder="说明部件、结构或关键笔画为何相同／不同；看不清时标记存疑。" /></label>
          {previous && <p className="hint">已记录：{previous.decision === 'same' ? '同形' : previous.decision === 'different' ? '不同' : '存疑'} · {previous.reviewer} · {previous.at}</p>}
          <div className="chip-row">
            {([['different', '记录为不同'], ['same', '记录为同形'], ['uncertain', '记录为存疑']] as const).map(([value, label]) =>
              <button className="chip" key={value} disabled={busy || disabled || inputChanged || !note.trim() || !reviewer.trim()} onClick={() => decide(value)}>{label}</button>)}
          </div>
        </div>
      </>}
      <p className="hint">搜索范围为已映射非空字形；未映射字形、GSUB／format-14 另查。逐项看完前不可写“未发现”；即使全部不同，也仅限本次查询和复核范围。</p>
    </>}
  </section>
}
