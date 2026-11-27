import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { distance, intersections, quadError, snapPoint, type Aids, type Point, type Quad, type SnapOptions } from "./geometry";
import "./frame-review.css";

interface PageItem { page: number; tier: string; split: string; review_note: string; status: string; revision: number }
interface Review { revision: number; status: string; body_quad: Quad; corner_confirmed: boolean[]; reviewer: string; note: string; spine_side: string }
interface Detail {
  row: PageItem & { width: number; height: number; image: string; image_sha256: string; spine_side: string | null; body_quad: Quad | null; original_reference_quad: Quad };
  initial_quad: Quad; review: Review | null; source_annotations_sha256: string; aids: Aids[];
}
interface Edit { quad: Quad; checked: boolean[]; side: string; note: string }
const names = ["左上", "右上", "右下", "左下"];
const tierNames: Record<string, string> = { pending: "待复核", core: "核心", challenge: "挑战" };
const statusNames: Record<string, string> = { unreviewed: "未复核", draft: "草稿", confirmed: "已复核", deferred: "暂缓" };
const kindNames = { candidate: "候选角点", intersection: "边线交点", line: "墨线段", fit: "拟合线（推定）", extension: "延长线", free: "自由定位" };
const clone = <T,>(value: T): T => structuredClone(value);

async function api<T>(body: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch("/dataset/frame-review", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal });
  const data = await response.json();
  if (!response.ok || !data.ok) throw new Error(data.error || "复核服务不可用");
  return data;
}

function localPoint(svg: SVGSVGElement, clientX: number, clientY: number): Point {
  const p = new DOMPoint(clientX, clientY).matrixTransform(svg.getScreenCTM()!.inverse());
  return [p.x, p.y];
}

function Corner({ index, detail, point, checked, aids, options, zoom, guides, active, onActive, onStart, onMove, onConfirm, onSearch }: {
  index: number; detail: Detail; point: Point; checked: boolean; aids: Aids; options: SnapOptions;
  zoom: number; guides: boolean; active: boolean; onActive: () => void; onStart: () => void;
  onMove: (point: Point) => void; onConfirm: (value: boolean) => void; onSearch: (center: Point) => Promise<void>;
}) {
  const [center, setCenter] = useState<Point>(point);
  const [hit, setHit] = useState("拖动十字或点击原图定位");
  const [searching, setSearching] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [selectedLines, setSelectedLines] = useState({ horizontal: "", vertical: "" });
  const svgRef = useRef<SVGSVGElement>(null);
  const [size, setSize] = useState([400, 260]);
  const drag = useRef<{ id: number; pan: boolean; start: Point; center: Point } | null>(null);
  useEffect(() => {
    if (!svgRef.current || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(entries => {
      const { width, height } = entries[0].contentRect;
      if (width > 0 && height > 0) setSize([width, height]);
    });
    observer.observe(svgRef.current);
    return () => observer.disconnect();
  }, []);
  const span = [size[0] / zoom, size[1] / zoom];
  const box = [center[0] - span[0] / 2, center[1] - span[1] / 2, ...span];
  const filteredAids = { ...aids, lines: aids.lines.filter(line => !selectedLines[line.axis] || selectedLines[line.axis] === line.id) };
  const cross = intersections(filteredAids, center);
  const visible = guides && !hidden;
  const inImage = (p: Point) => p[0] >= 0 && p[1] >= 0 && p[0] < detail.row.width && p[1] < detail.row.height;
  const choose = (p: Point, label: string) => { if (inImage(p)) { onStart(); onMove(p); setHit(label); onActive(); } };
  const move = (event: ReactPointerEvent<SVGSVGElement>) => {
    const svg = event.currentTarget, p = localPoint(svg, event.clientX, event.clientY);
    const scale = Math.abs(svg.getScreenCTM()!.a);
    const result = snapPoint(p, filteredAids, { ...options, enabled: options.enabled && !event.altKey }, 12 / scale, center);
    if (inImage(result.point)) onMove(result.point);
    setHit(`${kindNames[result.kind]} · ${result.label}`);
  };
  return <section className={`fr-corner ${active ? "is-active" : ""}`} data-corner={index} onFocus={onActive}>
    <div className="fr-card-head"><strong><span>{index + 1}</span> {names[index]}角</strong>
      <label className="fr-check"><input type="checkbox" checked={checked} onChange={e => onConfirm(e.target.checked)} />已确认此角</label>
    </div>
    <svg ref={svgRef} viewBox={box.join(" ")} className="fr-crop" tabIndex={0} aria-label={`${names[index]}角放大图`}
      onPointerDown={event => {
        if (event.button !== 0) return;
        event.preventDefault(); event.currentTarget.focus({ preventScroll: true }); onActive();
        event.currentTarget.setPointerCapture(event.pointerId);
        drag.current = { id: event.pointerId, pan: event.shiftKey, start: [event.clientX, event.clientY], center: [...center] };
        if (!event.shiftKey) { onStart(); move(event); }
      }}
      onPointerMove={event => {
        const d = drag.current;
        if (!d || d.id !== event.pointerId) return;
        if (d.pan) {
          const scale = Math.abs(event.currentTarget.getScreenCTM()!.a);
          setCenter([d.center[0] - (event.clientX - d.start[0]) / scale, d.center[1] - (event.clientY - d.start[1]) / scale]);
        } else move(event);
      }}
      onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}
      onKeyDown={event => {
        if (event.code === "Space") { event.preventDefault(); setHidden(true); return; }
        const delta: Record<string, Point> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
        if (delta[event.key]) {
          event.preventDefault(); const amount = event.shiftKey ? .1 : 1;
          choose([point[0] + delta[event.key][0] * amount, point[1] + delta[event.key][1] * amount], `手动微调 ${amount} px`);
        }
      }} onKeyUp={event => { if (event.code === "Space") setHidden(false); }} onBlur={() => setHidden(false)}>
      <image href={`/dataset/images/${detail.row.image}`} width={detail.row.width} height={detail.row.height} />
      {visible && <g pointerEvents="none">
        {filteredAids.lines.map(line => {
          const dx = line.b[0] - line.a[0], dy = line.b[1] - line.a[1], length = Math.hypot(dx, dy);
          const t = 500 / Math.max(length, 1);
          return <g key={line.id} className={`fr-guide ${line.source === "fit" ? "fr-fit" : ""}`}>
            {options.extensions && <line x1={line.a[0] - dx * t} y1={line.a[1] - dy * t} x2={line.b[0] + dx * t} y2={line.b[1] + dy * t} className="fr-extension" />}
            {options.lines && <line x1={line.a[0]} y1={line.a[1]} x2={line.b[0]} y2={line.b[1]} className={line.source === "fit" ? "fr-extension" : ""} />}
          </g>;
        })}
      </g>}
      {visible && options.intersections && cross.filter(c => inImage(c.point)).map(c => <circle key={c.id} cx={c.point[0]} cy={c.point[1]} r={2.5 / zoom} className="fr-intersection" pointerEvents="none" />)}
      {visible && options.points && aids.points.map(c => <g key={c.id} className="fr-candidate" onPointerDown={event => {
        if (event.shiftKey || event.altKey) return;
        event.stopPropagation(); event.preventDefault();
        const svg = event.currentTarget.ownerSVGElement!;
        svg.focus({ preventScroll: true }); svg.setPointerCapture(event.pointerId);
        drag.current = { id: event.pointerId, pan: false, start: [event.clientX, event.clientY], center: [...center] };
        choose(c.point, `已采用 · ${c.label}`);
      }}>
        <circle cx={c.point[0]} cy={c.point[1]} r={6 / zoom} /><title>{c.label} ({c.point.map(v => v.toFixed(2)).join(", ")})</title>
      </g>)}
      {!hidden && <g className="fr-current" pointerEvents="none">
        <circle cx={point[0]} cy={point[1]} r={8 / zoom} />
        <path d={`M${point[0] - 14 / zoom},${point[1]}h${28 / zoom} M${point[0]},${point[1] - 14 / zoom}v${28 / zoom}`} />
      </g>}
    </svg>
    <div className="fr-coords">
      {([0, 1] as const).map(axis => <label key={axis}>{axis ? "Y" : "X"}<input aria-label={`${names[index]}${axis ? "Y" : "X"}`} type="number" step="0.1" value={Number(point[axis].toFixed(3))}
        onChange={event => { if (!event.target.value) return; const next: Point = [...point]; next[axis] = Number(event.target.value); choose(next, "手动坐标"); }} /></label>)}
      <button onClick={() => setCenter([...point])}>居中</button>
      <button disabled={searching} onClick={async () => { setSearching(true); try { await onSearch(center); setSelectedLines({ horizontal: "", vertical: "" }); } finally { setSearching(false); } }}>{searching ? "检测中…" : "重找边线"}</button>
    </div>
    <div className="fr-line-picker">{(["horizontal", "vertical"] as const).map(axis => <label key={axis}>{axis === "horizontal" ? "横线" : "竖线"}
      <select aria-label={`${names[index]}${axis === "horizontal" ? "横线" : "竖线"}`} value={selectedLines[axis]} onChange={e => setSelectedLines({ ...selectedLines, [axis]: e.target.value })}>
        <option value="">全部候选</option>{aids.lines.filter(l => l.axis === axis).map((line, j) => <option key={line.id} value={line.id}>{j + 1} · {line.label} · {axis === "horizontal" ? "y" : "x"}≈{((line.a[axis === "horizontal" ? 1 : 0] + line.b[axis === "horizontal" ? 1 : 0]) / 2).toFixed(1)}</option>)}
      </select></label>)}</div>
    <div className="fr-hit" aria-live="polite">{hit}</div>
    <div className="fr-candidate-list"><span>候选角点</span>{aids.points.map(c => <button key={c.id} onClick={() => choose(c.point, `已采用 · ${c.label}`)} title={c.point.map(v => v.toFixed(2)).join(", ")}>{c.label}</button>)}
      {cross.length > 0 && <button onClick={() => {
        const nearest = [...cross].filter(c => inImage(c.point)).sort((a, b) => distance(a.point, point) - distance(b.point, point))[0];
        if (nearest) choose(nearest.point, `已采用交点 · ${nearest.label}`);
      }}>吸附最近交点</button>}
    </div>
  </section>;
}

export function FrameReview() {
  const [pages, setPages] = useState<PageItem[]>([]);
  const [page, setPage] = useState<number | null>(null);
  const [filter, setFilter] = useState("all");
  const [detail, setDetail] = useState<Detail | null>(null);
  const [edit, setEdit] = useState<Edit | null>(null);
  const [history, setHistory] = useState<Edit[]>([]);
  const [savedEdit, setSavedEdit] = useState("");
  const [reviewer, setReviewer] = useState(() => localStorage.getItem("frame-reviewer") || "");
  const [active, setActive] = useState(0);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const [zoom, setZoom] = useState(3);
  const [guides, setGuides] = useState(true);
  const [options, setOptions] = useState<SnapOptions>({ enabled: true, points: true, intersections: true, lines: true, extensions: true });
  const dirty = !!edit && JSON.stringify(edit) !== savedEdit;
  const generation = useRef(0);
  const editRef = useRef(edit); editRef.current = edit;
  const visiblePages = pages.filter(p => filter === "all" || (filter === "unreviewed" ? p.status !== "confirmed" : p.tier === filter));
  const currentIndex = visiblePages.findIndex(p => p.page === page);

  useEffect(() => {
    const originalTitle = document.title;
    document.title = "内容框四角复核 · 康熙字典";
    return () => { document.title = originalTitle; };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    api<{ pages: PageItem[] }>({ action: "index" }, controller.signal).then(data => {
      setPages(data.pages);
      const query = Number(new URLSearchParams(location.search).get("page"));
      setPage(data.pages.find(p => p.page === query)?.page ?? data.pages.find(p => p.tier === "pending" && p.status !== "confirmed")?.page ?? data.pages[0]?.page ?? null);
    }).catch(e => { if (!controller.signal.aborted) setError(String(e.message)); });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (page === null) return;
    const controller = new AbortController();
    const id = ++generation.current;
    setBusy(true); setError(""); setMessage(""); setDetail(null); setEdit(null); setHistory([]);
    api<Detail>({ action: "page", page }, controller.signal).then(data => {
      if (generation.current !== id) return;
      setDetail(data);
      const initial: Edit = { quad: clone(data.initial_quad), checked: data.review?.corner_confirmed ?? [false, false, false, false], side: data.review?.spine_side ?? data.row.spine_side ?? "", note: data.review?.note ?? "" };
      setSavedEdit(JSON.stringify(initial));
      const key = `frame-review:${data.source_annotations_sha256}:${page}`;
      let draft: { revision: number; edit: Edit } | null = null;
      try { draft = JSON.parse(localStorage.getItem(key) || "null"); } catch { /* An invalid browser draft cannot replace disk state. */ }
      const validDraft = draft?.edit && Array.isArray(draft.edit.quad) && draft.edit.quad.length === 4
        && draft.edit.quad.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite))
        && Array.isArray(draft.edit.checked) && draft.edit.checked.length === 4 && draft.edit.checked.every(v => typeof v === "boolean")
        && ["", "left", "right"].includes(draft.edit.side) && typeof draft.edit.note === "string";
      if (validDraft && draft && draft.revision === (data.review?.revision ?? 0) && !quadError(draft.edit.quad, data.row.width, data.row.height)) {
        setEdit(draft.edit); setMessage("已恢复此浏览器的未保存草稿");
      } else setEdit(initial);
      if (draft && draft.revision !== (data.review?.revision ?? 0)) setMessage("本地旧草稿与磁盘版本不同，已加载磁盘最新修订");
      const url = new URL(location.href); url.searchParams.set("page", String(page)); window.history.replaceState(null, "", url);
    }).catch(e => { if (!controller.signal.aborted) setError(String(e.message)); })
      .finally(() => { if (generation.current === id && !controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [page, reloadKey]);

  useEffect(() => {
    if (!detail || !edit) return;
    const key = `frame-review:${detail.source_annotations_sha256}:${detail.row.page}`;
    try {
      if (dirty) localStorage.setItem(key, JSON.stringify({ revision: detail.review?.revision ?? 0, edit }));
      else localStorage.removeItem(key);
    } catch { setMessage("浏览器草稿空间不足，请及时保存修订"); }
  }, [detail, edit, dirty]);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", warn); return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const checkpoint = () => { if (editRef.current) setHistory(h => [...h.slice(-59), clone(editRef.current!)]); };
  const update = (i: number, point: Point) => setEdit(old => {
    if (!old) return old;
    const next = clone(old); next.quad[i] = point.map(v => Math.round(v * 1000) / 1000) as Point;
    if (distance(old.quad[i], next.quad[i]) > .0001) next.checked[i] = false;
    return next;
  });
  const navigate = (target: number) => { if (!busy && (!dirty || confirm("本页有未保存修订，浏览器已保留草稿。仍要切换页面吗？"))) setPage(target); };
  const save = async (status: string) => {
    if (!detail || !edit) return;
    setBusy(true); setError(""); setMessage("");
    try {
      const result = await api<{ review: Review }>({ action: "save", page, source_annotations_sha256: detail.source_annotations_sha256,
        image_sha256: detail.row.image_sha256, base_revision: detail.review?.revision ?? 0, body_quad: edit.quad,
        corner_confirmed: edit.checked, spine_side: edit.side, reviewer, note: edit.note, status });
      setDetail({ ...detail, review: result.review }); setSavedEdit(JSON.stringify(edit));
      setPages(old => old.map(p => p.page === page ? { ...p, status, revision: result.review.revision } : p));
      setMessage(`${statusNames[status]}已保存 · 修订 ${result.review.revision}`);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const invalid = edit && detail ? quadError(edit.quad, detail.row.width, detail.row.height) : null;
  const exportDraft = () => {
    if (!edit || !detail) return;
    const payload = { schema: "guji-frame-human-review-draft/1", page, source_annotations_sha256: detail.source_annotations_sha256,
      image_sha256: detail.row.image_sha256, base_revision: detail.review?.revision ?? 0,
      body_quad: edit.quad, corner_confirmed: edit.checked, spine_side: edit.side, reviewer, note: edit.note, status: "draft" };
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2) + "\n"], { type: "application/json" }));
    const a = document.createElement("a"); a.href = url; a.download = `frame-review-${page}-draft.json`; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const search = async (i: number, center: Point) => {
    const id = generation.current;
    try {
      const result = await api<Aids>({ action: "aids", page, corner: i, center });
      if (generation.current === id) setDetail(old => old ? { ...old, aids: old.aids.map((a, j) => j === i ? result : a) } : old);
    } catch (e) { if (generation.current === id) setError((e as Error).message); }
  };
  return <div className="frame-review">
    <header className="fr-header"><div><a href="/">← 返回校对</a><h1>内容框四角复核</h1></div><span className="fr-progress">{pages.filter(p => p.status === "confirmed").length} / {pages.length} 页已复核</span>
      <label>范围<select value={filter} onChange={e => setFilter(e.target.value)}><option value="all">全部 72 页</option><option value="unreviewed">尚未完成</option><option value="pending">待复核难页</option><option value="core">核心集</option><option value="challenge">挑战集</option></select></label>
      <button disabled={busy || currentIndex <= 0} onClick={() => navigate(visiblePages[currentIndex - 1].page)}>上一页</button>
      <select aria-label="复核页码" value={page ?? ""} onChange={e => navigate(Number(e.target.value))} disabled={busy}>
        {page !== null && !visiblePages.some(p => p.page === page) && <option value={page}>@{page} · 当前页</option>}
        {visiblePages.map(p => <option key={p.page} value={p.page}>@{p.page} · {tierNames[p.tier]} · {statusNames[p.status]}</option>)}
      </select><button disabled={busy || currentIndex >= visiblePages.length - 1 || !visiblePages.length} onClick={() => navigate(visiblePages[currentIndex + 1].page)}>下一页</button>
    </header>
    <div className="fr-tools"><label><input type="checkbox" checked={options.enabled} onChange={e => setOptions({ ...options, enabled: e.target.checked })} />自动磁吸</label>
      {([['points', '候选角点'], ['intersections', '交叉点'], ['lines', '边缘线'], ['extensions', '延长线']] as const).map(([key, title]) => <label key={key}><input type="checkbox" checked={options[key]} onChange={e => setOptions({ ...options, [key]: e.target.checked })} />{title}</label>)}
      <span className="fr-tool-divider" />
      <label>放大<select value={zoom} onChange={e => setZoom(Number(e.target.value))}>{[2, 3, 4, 6, 8].map(z => <option key={z} value={z}>{z}×</option>)}</select></label>
      <label><input type="checkbox" checked={guides} onChange={e => setGuides(e.target.checked)} />辅助线</label>
      <button disabled={!history.length || busy} onClick={() => { setEdit(clone(history[history.length - 1])); setHistory(h => h.slice(0, -1)); }}>撤销</button>
      <button disabled={!edit || busy} onClick={exportDraft}>导出本页</button>
      <button disabled={!detail || busy} onClick={() => {
        if (!detail || (dirty && !confirm("重新载入会放弃当前未保存修改；如需保留，请先导出本页。继续吗？"))) return;
        localStorage.removeItem(`frame-review:${detail.source_annotations_sha256}:${detail.row.page}`);
        setReloadKey(k => k + 1);
      }}>重载本页</button>
      <span className="fr-help">Alt 暂停磁吸 · Shift 拖动平移 · 方向键 1 px，Shift 0.1 px · 空格查看净图</span>
    </div>
    {error && <div className="fr-alert" role="alert">{error}</div>}
    {message && <div className="fr-message" role="status">{message}</div>}
    {!detail || !edit ? <div className="fr-loading">{busy ? "正在读取原图与角点候选…" : "等待复核数据"}</div> : <main className="fr-layout">
      <aside className="fr-overview"><div className="fr-section-title"><strong>@{page}</strong><span>{tierNames[detail.row.tier]} · {detail.row.split}</span></div>
        <svg viewBox={`0 0 ${detail.row.width} ${detail.row.height}`} aria-label="整页内容框预览">
          <image href={`/dataset/images/${detail.row.image}`} width={detail.row.width} height={detail.row.height} />
          <polygon points={edit.quad.map(p => p.join(",")).join(" ")} className="fr-outline" />
          {edit.quad.map((p, i) => <g key={i} className={`fr-overview-point ${active === i ? "selected" : ""}`} onClick={() => { setActive(i); document.querySelector<SVGSVGElement>(`[data-corner="${i}"] .fr-crop`)?.focus(); }}>
            <circle cx={p[0]} cy={p[1]} r={24} /><text x={p[0]} y={p[1] + 7} textAnchor="middle">{i + 1}</text>
          </g>)}
        </svg>
        <p className="fr-policy">取粗框的正文侧内缘，沿正文分隔线排除整条鱼尾栏。鱼尾侧角点允许使用边线延长交点。</p>
        <label>鱼尾栏所在侧<select value={edit.side} onChange={e => { checkpoint(); setEdit({ ...edit, side: e.target.value, checked: [false, false, false, false] }); }}><option value="">请选择</option><option value="left">左侧</option><option value="right">右侧</option></select></label>
        <details><summary>原复核说明</summary><p>{detail.row.review_note}</p></details>
        <div className="fr-legend"><span className="fr-legend-current">＋ 当前角点</span><span className="fr-legend-candidate">○ 候选点</span><span className="fr-legend-pixel">— 原图线段</span><span className="fr-legend-fit">┄ 拟合／延长线</span></div>
      </aside>
      <div className="fr-work"><div className="fr-corners">{[0, 1, 3, 2].map(i => <Corner key={`${page}-${i}`} index={i} detail={detail} point={edit.quad[i]} checked={edit.checked[i]} aids={detail.aids[i]} options={options} zoom={zoom} guides={guides} active={active === i}
        onActive={() => setActive(i)} onStart={checkpoint} onMove={p => update(i, p)} onConfirm={value => { checkpoint(); setEdit(old => old ? { ...old, checked: old.checked.map((v, j) => j === i ? value : v) } : old); }} onSearch={center => search(i, center)} />)}</div>
        <div className="fr-save-panel"><div className="fr-save-fields"><label>复核人<input value={reviewer} placeholder="姓名或代号" maxLength={80} onChange={e => { setReviewer(e.target.value); localStorage.setItem("frame-reviewer", e.target.value); }} /></label>
          <label className="fr-note">备注<textarea value={edit.note} placeholder="记录断线、裁边、外推依据或暂缓原因" maxLength={3000} onChange={e => setEdit({ ...edit, note: e.target.value })} /></label></div>
          <div className="fr-save-actions"><span>{invalid || `${edit.checked.filter(Boolean).length}/4 角已确认 · ${dirty ? "有未保存修订" : detail.review ? statusNames[detail.review.status] : "尚未保存"}`}</span>
            <button disabled={busy || !!invalid} onClick={() => void save("draft")}>保存草稿</button>
            <button disabled={busy || !!invalid || !edit.note.trim()} onClick={() => void save("deferred")}>暂缓复核</button>
            <button className="fr-primary" disabled={busy || !!invalid || !edit.checked.every(Boolean) || !reviewer.trim() || !edit.side} onClick={() => void save("confirmed")}>{busy ? "保存中…" : "完成本页复核"}</button>
          </div><p className="fr-save-help">移动角点会取消该角确认。候选点与拟合线用于辅助观察；确认后才记为人工复核，修订保存到独立人工记录。</p>
        </div>
      </div>
    </main>}
  </div>;
}
