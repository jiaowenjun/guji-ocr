import { useEffect, useRef, useState } from 'react'
import { autoOutcome, autoRequest, type AutoJob } from '../core/fontAuto'
import type { GlyphDB } from '../core/glyphStore'
import { IdsText } from './IdsText'

export function FontAutomation({ onIds, db }: { onIds: (ids: string) => void; db: GlyphDB }) {
  const [image, setImage] = useState('')
  const [filename, setFilename] = useState('')
  const [ids, setIds] = useState('')
  const [donors, setDonors] = useState('')
  const [job, setJob] = useState<AutoJob | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const version = useRef(0)
  const live = useRef(true)
  const inputVersion = useRef(0)
  const running = job?.state === 'queued' || job?.state === 'running'

  useEffect(() => {
    live.current = true
    const token = ++version.current
    const id = localStorage.getItem('guji-font-auto:last')
    if (id) autoRequest(`/${id}`).then(next => {
      if (live.current && version.current === token) setJob(next)
    }).catch(e => { if (live.current && version.current === token) setError(String(e)) })
    return () => { live.current = false; ++version.current; ++inputVersion.current }
  }, [])

  useEffect(() => {
    if (!job || !running) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => {
      try {
        const next = await autoRequest(`/${job.job_id}`)
        if (cancelled) return
        setJob(next)
        if (['queued', 'running'].includes(next.state)) timer = setTimeout(poll, 3000)
      } catch (e) { if (!cancelled) setError(String(e).replace(/^Error: /, '')) }
    }
    timer = setTimeout(poll, 1500)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [job?.job_id, running])

  function load(file?: File) {
    if (!file) return
    const token = ++inputVersion.current
    setImage(''); setFilename(''); setError('')
    if (file.size > 4_000_000) { setError('请提供 4MB 以内的单字截图'); return }
    const reader = new FileReader()
    reader.onload = () => {
      if (live.current && inputVersion.current === token) {
        setImage(String(reader.result).split(',')[1]); setFilename(file.name)
      }
    }
    reader.onerror = () => { if (live.current && inputVersion.current === token) setError('读取截图失败') }
    reader.readAsDataURL(file)
  }

  async function start() {
    const token = ++version.current
    setBusy(true); setError('')
    try {
      const next = await autoRequest('', { screenshot: image, ids: ids.trim(), donors })
      localStorage.setItem('guji-font-auto:last', next.job_id)
      if (live.current && version.current === token) setJob(next)
    } catch (e) { if (live.current && version.current === token) setError(String(e).replace(/^Error: /, '')) }
    finally { if (live.current) setBusy(false) }
  }

  async function refresh() {
    if (!job) return
    const token = version.current
    setError('')
    try {
      const next = await autoRequest(`/${job.job_id}`)
      if (live.current && token === version.current) setJob(next)
    } catch (e) { if (live.current && token === version.current) setError(String(e).replace(/^Error: /, '')) }
  }

  return <section className="panel font-automation" aria-label="自动处理单字截图">
    <div className="font-authoring-heading"><h3>截图自动构字</h3><span className="badge source">本地自动流程</span></div>
    <p className="hint">上传一次，自动完成查重、IDS 候选、原生部件构字、字位分配和字体输出，无须逐项点击复核。</p>
    <p className="hint">当前识别使用已归档来源和有限部件库。新字自动写入完整试用字体；生产字库保持原样，识别失败会保留诊断。</p>
    <div className="shape-inputs">
      <label>单字截图<input type="file" aria-label="自动构字截图" accept="image/png,image/jpeg,image/webp"
        disabled={running || busy} onChange={e => load(e.target.files?.[0])} /></label>
      {filename && <span className="hint">{filename}</span>}
    </div>
    <details><summary>可选：已有 IDS 或指定供体</summary>
      <div className="shape-inputs">
        <label>IDS（留空自动提出）<input aria-label="自动构字IDS提示" value={ids} disabled={running || busy} onChange={e => setIds(e.target.value)} /></label>
        <label>供体（可选）<input aria-label="自动构字供体" value={donors} disabled={running || busy} onChange={e => setDonors(e.target.value.replace(/\s/g, ''))} /></label>
      </div>
    </details>
    <div className="chip-row">
      <button className="primary" disabled={!image || running || busy} onClick={start}>{running ? '正在自动处理…' : '一键自动处理'}</button>
      {job && <button className="chip" disabled={busy} onClick={refresh}>刷新自动任务</button>}
    </div>
    {error && <p role="alert" className="authoring-error">{error}</p>}
    {running && <p role="status">{job?.message}。首次全字体搜索需数分钟，关闭页面后本地服务会继续运行。</p>}
    {job?.state === 'failed' && <p role="alert" className="authoring-error">自动处理失败：{job.message}</p>}
    {job?.result && <div className="auto-result">
      <strong>{autoOutcome[job.result.outcome]}</strong>
      <p>{job.message}</p>
      {job.svg && <img className="auto-glyph" src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(job.svg)}`} alt="自动生成字形" />}
      {job.result.ids && <p>IDS：<IdsText ids={job.result.ids} db={db} /> · 字位：{job.result.cp} · {job.result.font}</p>}
      <p className="hint">{job.result.identity_status === 'archived-source-replay' ? '精确匹配既有来源，复用历史选用构形。' : '机器候选；几何相似不等于字符身份已确认。'}</p>
      {!job.result.source_fonts_current && <p className="authoring-error">源字体已经变化，当前为历史输出，请重新运行。</p>}
      <div className="chip-row">
        <a className="chip" href={`/api/font-auto/${job.job_id}/download`} download>下载自动产物与证据包</a>
        {job.result.ids && <button className="chip" onClick={() => onIds(job.result!.ids!)}>在工坊中打开 IDS</button>}
      </div>
      {job.result.recognition.ranked && <details><summary>查看机器提出的其他候选</summary>
        <ul>{job.result.recognition.ranked.map((r, i) => <li key={`${i}-${r.ids}`}><IdsText ids={r.ids} db={db} /> · 渲染距离 {r.render_distance}</li>)}</ul>
      </details>}
    </div>}
  </section>
}
