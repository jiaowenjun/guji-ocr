import { useEffect, useRef, useState } from 'react'
import { composeFont, decodeBytes, downloadCandidate, type ComposeResult } from '../core/fontCompose'
import { GUJI_STACK } from '../core/gujiFont'
import { FontShapeSearch } from './FontShapeSearch'

export function FontComposer({ ids }: { ids: string }) {
  const [result, setResult] = useState<ComposeResult | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [reuse, setReuse] = useState(true)
  const [gap, setGap] = useState(24)
  const [ratio, setRatio] = useState(50)
  const [autoRatio, setAutoRatio] = useState(true)
  const [choices, setChoices] = useState<Record<string, string>>({})
  const [family, setFamily] = useState<string | null>(null)
  const [fontError, setFontError] = useState('')
  const [checkpointA, setCheckpointA] = useState<string | null>(null)
  const [sameFound, setSameFound] = useState(false)
  const generation = useRef(0)
  const mounted = useRef(true)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  useEffect(() => {
    generation.current++
    setResult(null)
    setChoices({})
    setError('')
  }, [ids])

  useEffect(() => {
    setFamily(null)
    setFontError('')
    if (!result) return
    let current = true
    const name = `GujiCandidate${Date.now()}`
    const font = new FontFace(name, decodeBytes(result.preview_font))
    font.load().then(() => {
      if (!current) return
      document.fonts.add(font)
      setFamily(name)
    }).catch(() => { if (current) setFontError('试用字体加载失败，请下载构字包检查。') })
    return () => { current = false; document.fonts.delete(font) }
  }, [result])

  async function generate() {
    const token = ++generation.current
    setBusy(true)
    setError('')
    setResult(null)
    try {
      const next = await composeFont({ ids, use_recipe: reuse, gap: reuse ? 24 : gap,
        ratio: reuse || autoRatio ? null : ratio / 100, choices: reuse ? {} : choices })
      if (mounted.current && token === generation.current) setResult(next)
    } catch (e) {
      if (mounted.current && token === generation.current) setError(String(e).replace(/^Error: /, ''))
    } finally { if (mounted.current) setBusy(false) }
  }

  const stale = result != null && (result.ids !== ids || result.request.use_recipe !== reuse ||
    (!reuse && (result.request.gap !== gap || result.request.ratio !== (autoRatio ? null : ratio / 100) ||
      JSON.stringify(result.request.choices ?? {}) !== JSON.stringify(choices))))
  const fileBase = `ids-${[...ids].map(c => c.codePointAt(0)!.toString(16)).join('-')}`.slice(0, 180)

  return <section className="panel font-authoring" aria-labelledby="font-authoring-heading">
    <div className="font-authoring-heading">
      <div><h3 id="font-authoring-heading">构字与导出</h3>
        <p className="hint">选取小字字体的原生部件，生成 SVG、可重建配方和试用字体。</p></div>
      <span className="badge source">候选工作区</span>
    </div>
    <FontShapeSearch ids={ids} onCheckpointA={(id, same) => { setCheckpointA(id); setSameFound(same) }} />
    <div className="authoring-controls">
      <label><input type="checkbox" checked={reuse} onChange={e => { setReuse(e.target.checked); setChoices({}) }} />优先复用审定配方</label>
      {!reuse && <>
        <label>部件间距 <input aria-label="部件间距" type="number" min="0" max="120" value={gap}
          onChange={e => setGap(Number(e.target.value))} /> 单位</label>
        <label><input type="checkbox" checked={autoRatio} onChange={e => setAutoRatio(e.target.checked)} />按部件原生尺寸分配比例</label>
        {!autoRatio && <label>首部占比 <input aria-label="首部占比" type="range" min="15" max="85" value={ratio}
          onChange={e => setRatio(Number(e.target.value))} />{ratio}%</label>}
      </>}
      <button className="primary" disabled={busy || sameFound || !ids.trim() || !Number.isFinite(gap)} onClick={generate}>
        {busy ? '正在生成…' : '生成构字候选'}
      </button>
    </div>
    <p className="hint">新组合支持左右、上下及三分结构；已有审定配方可保留复杂构形。试用字体使用独立字族。</p>
    {busy && <p role="status" className="hint">读取供体、检查轮廓并生成导出包…</p>}
    {error && <p role="alert" className="authoring-error">{error}</p>}
    {result && <>
      <div className="authoring-result-title">
        <span className="badge ok">{result.mode === 'reviewed-recipe' ? `复用 U+${result.existing_cp} 审定字形` : '新组合候选'}</span>
        <span className="hint">{result.checks.contours} 条轮廓 · {result.checks.points} 个点</span>
        {stale && <span className="badge bad">参数已修改，请重新生成</span>}
      </div>
      <FontShapeSearch key={`${result.ids}-${String((result.recipe.approved_glyph as { compiled_sha256: string }).compiled_sha256)}`}
        ids={ids} result={result} disabled={stale || sameFound} checkpointA={checkpointA} />
      <div className="authoring-result">
        <div className="authoring-glyph">
          <svg viewBox="0 0 1024 1200" role="img" aria-label={`${result.ids} 构字候选`}>
            <g transform="translate(0 1024) scale(1 -1)"><path d={result.outline} fill="currentColor" /></g>
          </svg>
          <span className="hint" style={{ fontFamily: GUJI_STACK }}>{result.ids}</span>
        </div>
        <div className="authoring-details">
          {result.nodes.length > 0 && <div className="authoring-parts">
            {result.nodes.map(node => <label key={node.address}>
              <span style={{ fontFamily: GUJI_STACK }}>{node.ids}</span>
              <select aria-label={`${node.ids}供体`} value={choices[node.address] ?? node.selected}
                disabled={reuse} onChange={e => setChoices({ ...choices, [node.address]: e.target.value })}>
                {node.options.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
              </select>
            </label>)}
          </div>}
          {family && <div className="authoring-sizes" aria-label="小字号横竖排预览">
            {[16, 24, 32, 48].map(size => <div key={size}>
              <span className="hint">{size}px</span>
              <span className="authoring-sample" style={{ fontFamily: family, fontSize: size }}>{'\uE000\uE000\uE000'}</span>
              <span className="authoring-sample vertical" style={{ fontFamily: family, fontSize: size }}>{'\uE000\uE000'}</span>
            </div>)}
          </div>}
          {fontError && <p role="alert">{fontError}</p>}
          {result.warnings.map(warning => <p key={warning} className="hint">{warning}</p>)}
          {result.identity.candidates.length > 0 && <p className="hint">
            已有索引候选：{result.identity.candidates.map(c => `${c.char} U+${c.cp}${c.fonts.length ? '（字体可用）' : '（字体缺收）'}`).join('、')}。
          </p>}
          <p className="hint">{result.identity.note}</p>
          <div className="chip-row">
            <button className="chip" disabled={stale} onClick={() => downloadCandidate(`${fileBase}.svg`, result.svg, 'image/svg+xml')}>下载 SVG</button>
            <button className="chip" disabled={stale} onClick={() => downloadCandidate(`${fileBase}-recipe.json`, JSON.stringify(result.recipe, null, 2), 'application/json')}>下载配方</button>
            <button className="primary" disabled={stale} onClick={() => downloadCandidate(`${fileBase}.zip`, decodeBytes(result.archive), 'application/zip')}>下载完整构字包</button>
          </div>
          <p className="hint">构字包含 SVG、配方、试用字体、检索用图与校验清单。正式收录前需确认编码、同形字检索和字形质量。</p>
        </div>
      </div>
    </>}
  </section>
}
