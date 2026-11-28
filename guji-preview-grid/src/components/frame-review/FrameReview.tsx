import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { toast } from "sonner";
import { distance, intersections, quadError, snapPoint, type Aids, type Point, type Quad, type SnapOptions } from "./geometry";
import "./frame-review.css";

interface PageItem { page: number; tier: string; split: string; review_note: string; status: string; revision: number; audit_priority?: string }
interface Review { revision: number; status: string; body_quad: Quad; corner_confirmed: boolean[]; reviewer: string; note: string; spine_side: string }
interface Detail {
  row: PageItem & { width: number; height: number; image: string; image_sha256: string; spine_side: string | null; body_quad: Quad | null; original_reference_quad: Quad };
  initial_quad: Quad; review: Review | null; source_annotations_sha256: string; aids: Aids[];
}
interface Edit { quad: Quad; checked: boolean[]; side: string }
const names = ["左上", "右上", "右下", "左下"];
const tierNames: Record<string, string> = { pending: "待复核", core: "核心", challenge: "挑战", "training-audit": "训练集抽查" };
const statusNames: Record<string, string> = { unreviewed: "未复核", draft: "草稿", confirmed: "已复核", deferred: "暂缓" };
const priorityNames: Record<string, string> = { high: "高优先", medium: "中优先", low: "低优先" };
const clone = <T,>(value: T): T => structuredClone(value);
const DEFAULT_SNAP: SnapOptions = { enabled: true, points: true, intersections: true, lines: true, extensions: true };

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

function nudge(edit: Edit, i: number, point: Point): Edit {
  const next = clone(edit); next.quad[i] = point.map(v => Math.round(v * 1000) / 1000) as Point;
  if (distance(edit.quad[i], next.quad[i]) > .0001) next.checked[i] = false;
  return next;
}

function Corner({ index, detail, point, quad, checked, aids, zoom, active, onActive, onStart, onMove }: {
  index: number; detail: Detail; point: Point; quad: Quad; checked: boolean; aids: Aids;
  zoom: number; active: boolean; onActive: () => void; onStart: () => void;
  onMove: (point: Point) => void;
}) {
  const [center, setCenter] = useState<Point>(point);
  const [hidden, setHidden] = useState(false);
  const [nearPoint, setNearPoint] = useState<string | null>(null);
  const [nearCross, setNearCross] = useState<string | null>(null);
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
  const cross = intersections(aids, center);
  const visible = !hidden;
  const inImage = (p: Point) => p[0] >= 0 && p[1] >= 0 && p[0] < detail.row.width && p[1] < detail.row.height;
  const choose = (p: Point) => { if (inImage(p)) { onStart(); onMove(p); onActive(); } };
  const move = (event: ReactPointerEvent<SVGSVGElement>) => {
    const svg = event.currentTarget, p = localPoint(svg, event.clientX, event.clientY);
    const scale = Math.abs(svg.getScreenCTM()!.a);
    const result = snapPoint(p, aids, { ...DEFAULT_SNAP, enabled: !event.altKey }, 12 / scale, center);
    if (inImage(result.point)) onMove(result.point);
  };
  return <section className={`fr-corner ${active ? "is-active" : ""}`} data-corner={index} onFocus={onActive}>
    <div className="fr-card-head"><strong><span>{index + 1}</span> {names[index]}角</strong>
      <span className={`fr-badge ${checked ? "is-confirmed" : ""}`}>{checked ? "✓ 已确认" : "未确认"}</span>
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
        // Reveal the nearest candidate/intersection near the cursor without requiring a drag; snapping always sees them all.
        const svg = event.currentTarget, p = localPoint(svg, event.clientX, event.clientY);
        const scale = Math.abs(svg.getScreenCTM()!.a);
        const reach = 14 / scale;
        const nearestOf = (list: { id: string; point: Point }[]) => list.reduce((best, c) => {
          const d = distance(c.point, p);
          return best && best.d <= d ? best : { id: c.id, d };
        }, null as { id: string; d: number } | null);
        const nearP = nearestOf(aids.points);
        const nearC = nearestOf(cross);
        setNearPoint(nearP && nearP.d < reach ? nearP.id : null);
        setNearCross(nearC && nearC.d < reach ? nearC.id : null);
        const d = drag.current;
        if (!d || d.id !== event.pointerId) return;
        if (d.pan) {
          setCenter([d.center[0] - (event.clientX - d.start[0]) / scale, d.center[1] - (event.clientY - d.start[1]) / scale]);
        } else move(event);
      }}
      onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}
      onPointerLeave={() => { setNearPoint(null); setNearCross(null); }}
      onKeyDown={event => { if (event.code === "Space") { event.preventDefault(); setHidden(true); } }}
      onKeyUp={event => { if (event.code === "Space") setHidden(false); }} onBlur={() => setHidden(false)}>
      <image href={`/dataset/images/${detail.row.image}`} width={detail.row.width} height={detail.row.height} />
      {!hidden && <g className="fr-quad" pointerEvents="none">
        {quad.map((p, j) => <line key={j} x1={p[0]} y1={p[1]} x2={quad[(j + 1) % 4][0]} y2={quad[(j + 1) % 4][1]} />)}
      </g>}
      {visible && cross.filter(c => inImage(c.point) && c.id === nearCross).map(c => <circle key={c.id} cx={c.point[0]} cy={c.point[1]} r={2.5 / zoom} className="fr-intersection" pointerEvents="none" />)}
      {visible && aids.points.filter(c => c.id === nearPoint).map(c => <g key={c.id} className="fr-candidate" onPointerDown={event => {
        if (event.shiftKey || event.altKey) return;
        event.stopPropagation(); event.preventDefault();
        const svg = event.currentTarget.ownerSVGElement!;
        svg.focus({ preventScroll: true }); svg.setPointerCapture(event.pointerId);
        drag.current = { id: event.pointerId, pan: false, start: [event.clientX, event.clientY], center: [...center] };
        choose(c.point);
      }}>
        <circle cx={c.point[0]} cy={c.point[1]} r={6 / zoom} /><title>{c.label} ({c.point.map(v => v.toFixed(2)).join(", ")})</title>
      </g>)}
      {!hidden && <g className="fr-current" pointerEvents="none">
        <circle cx={point[0]} cy={point[1]} r={8 / zoom} />
        <path d={`M${point[0] - 14 / zoom},${point[1]}h${28 / zoom} M${point[0]},${point[1] - 14 / zoom}v${28 / zoom}`} />
      </g>}
      {!hidden && ([["←", "left", -1, 0], ["↑", "up", 0, -1], ["↓", "down", 0, 1], ["→", "right", 1, 0]] as const).map(([label, dir, dx, dy]) => {
        const s = 28 / zoom, off = 34 / zoom, bx = point[0] + dx * off, by = point[1] + dy * off;
        return <g key={dir} className="fr-float-btn" data-nudge={dir} role="button" aria-label={`${names[index]}角向${label}微调 1 px`}
          onPointerDown={event => { if (event.button !== 0 || event.shiftKey || event.altKey) return; event.stopPropagation(); event.preventDefault(); choose([point[0] + dx, point[1] + dy]); }}>
          <rect x={bx - s / 2} y={by - s / 2} width={s} height={s} rx={5 / zoom} />
          <text x={bx} y={by} fontSize={14 / zoom}>{label}</text>
        </g>;
      })}
    </svg>
  </section>;
}

export function FrameReview() {
  const scope = new URLSearchParams(location.search).get("scope") === "training-audit-v1" ? "training-audit-v1" : "geometry-eval-v1";
  const trainingAudit = scope === "training-audit-v1";
  const [pages, setPages] = useState<PageItem[]>([]);
  const [page, setPage] = useState<number | null>(null);
  const [filter, setFilter] = useState("all");
  const [detail, setDetail] = useState<Detail | null>(null);
  const [edit, setEdit] = useState<Edit | null>(null);
  const [history, setHistory] = useState<Edit[]>([]);
  const [savedEdit, setSavedEdit] = useState("");
  const [active, setActive] = useState(0);
  const [busy, setBusy] = useState(false);
  const [zoom, setZoom] = useState(3);
  const dirty = !!edit && JSON.stringify(edit) !== savedEdit;
  const generation = useRef(0);
  const editRef = useRef(edit); editRef.current = edit;
  const visiblePages = pages.filter(p => filter === "all" || (filter === "unreviewed" ? p.status !== "confirmed" : p.tier === filter));
  const currentIndex = visiblePages.findIndex(p => p.page === page);

  useEffect(() => {
    const originalTitle = document.title;
    document.title = trainingAudit ? "训练集内容框抽查 · 康熙字典" : "内容框四角复核 · 康熙字典";
    return () => { document.title = originalTitle; };
  }, [trainingAudit]);

  useEffect(() => {
    const controller = new AbortController();
    api<{ pages: PageItem[] }>({ action: "index", scope }, controller.signal).then(data => {
      setPages(data.pages);
      const query = Number(new URLSearchParams(location.search).get("page"));
      setPage(data.pages.find(p => p.page === query)?.page
        ?? data.pages.find(p => p.audit_priority === "high" && p.status !== "confirmed")?.page
        ?? data.pages.find(p => p.tier === "pending" && p.status !== "confirmed")?.page
        ?? data.pages[0]?.page ?? null);
    }).catch(e => { if (!controller.signal.aborted) toast.error(String(e.message)); });
    return () => controller.abort();
  }, [scope]);

  useEffect(() => {
    if (page === null) return;
    const controller = new AbortController();
    const id = ++generation.current;
    setBusy(true); setDetail(null); setEdit(null); setHistory([]);
    api<Detail>({ action: "page", page, scope }, controller.signal).then(data => {
      if (generation.current !== id) return;
      setDetail(data);
      const initial: Edit = { quad: clone(data.initial_quad), checked: data.review?.corner_confirmed ?? [false, false, false, false], side: data.review?.spine_side ?? data.row.spine_side ?? "" };
      setSavedEdit(JSON.stringify(initial));
      const key = `frame-review:${data.source_annotations_sha256}:${page}`;
      let draft: { revision: number; edit: Edit } | null = null;
      try { draft = JSON.parse(localStorage.getItem(key) || "null"); } catch { /* An invalid browser draft cannot replace disk state. */ }
      const validDraft = draft?.edit && Array.isArray(draft.edit.quad) && draft.edit.quad.length === 4
        && draft.edit.quad.every(p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite))
        && Array.isArray(draft.edit.checked) && draft.edit.checked.length === 4 && draft.edit.checked.every(v => typeof v === "boolean")
        && ["", "left", "right"].includes(draft.edit.side);
      if (validDraft && draft && draft.revision === (data.review?.revision ?? 0) && !quadError(draft.edit.quad, data.row.width, data.row.height)) {
        setEdit({ quad: draft.edit.quad, checked: draft.edit.checked, side: draft.edit.side }); toast("已恢复此浏览器的未保存草稿");
      } else setEdit(initial);
      if (draft && draft.revision !== (data.review?.revision ?? 0)) toast("本地旧草稿与磁盘版本不同，已加载磁盘最新修订");
      const url = new URL(location.href); url.searchParams.set("page", String(page)); window.history.replaceState(null, "", url);
    }).catch(e => { if (!controller.signal.aborted) toast.error(String(e.message)); })
      .finally(() => { if (generation.current === id && !controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [page]);

  useEffect(() => {
    if (!detail || !edit) return;
    const key = `frame-review:${detail.source_annotations_sha256}:${detail.row.page}`;
    try {
      if (dirty) localStorage.setItem(key, JSON.stringify({ revision: detail.review?.revision ?? 0, edit }));
      else localStorage.removeItem(key);
    } catch { toast.error("浏览器草稿空间不足，请及时保存修订"); }
  }, [detail, edit, dirty]);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", warn); return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const checkpoint = () => { if (editRef.current) setHistory(h => [...h.slice(-59), clone(editRef.current!)]); };
  const update = (i: number, point: Point) => setEdit(old => old ? nudge(old, i, point) : old);
  // Arrow keys nudge the active corner from anywhere on the page, no focus required.
  useEffect(() => {
    if (!detail || !edit) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if ((event.target as HTMLElement | null)?.closest?.("input, textarea, select, [contenteditable]")) return;
      const delta: Record<string, Point> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
      const d = delta[event.key];
      if (!d) return;
      event.preventDefault();
      const p = edit.quad[active];
      const next: Point = [p[0] + d[0] * (event.shiftKey ? .1 : 1), p[1] + d[1] * (event.shiftKey ? .1 : 1)];
      if (next[0] < 0 || next[1] < 0 || next[0] >= detail.row.width || next[1] >= detail.row.height) return;
      setHistory(h => [...h.slice(-59), clone(edit)]);
      setEdit(old => old ? nudge(old, active, next) : old);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [detail, edit, active]);
  const navigate = (target: number) => { if (!busy && (!dirty || confirm("本页有未保存修订，浏览器已保留草稿。仍要切换页面吗？"))) setPage(target); };
  const saveEdit = async (editData: Edit, status: string): Promise<boolean> => {
    if (!detail) return false;
    setBusy(true);
    try {
      const result = await api<{ review: Review }>({ action: "save", page, scope, source_annotations_sha256: detail.source_annotations_sha256,
        image_sha256: detail.row.image_sha256, base_revision: detail.review?.revision ?? 0, body_quad: editData.quad,
        corner_confirmed: editData.checked, spine_side: editData.side, reviewer: "", note: "", status });
      setDetail({ ...detail, review: result.review }); setSavedEdit(JSON.stringify(editData));
      setPages(old => old.map(p => p.page === page ? { ...p, status, revision: result.review.revision } : p));
      toast.success(`${statusNames[status]}已保存 · 修订 ${result.review.revision}`);
      return true;
    } catch (e) { toast.error((e as Error).message); return false; } finally { setBusy(false); }
  };
  // One button: confirm every corner, save the confirmed revision, then move on.
  const finish = async () => {
    if (!detail || !edit || busy || invalid) return;
    if (!edit.side) {
      toast.error("请先在左侧选择鱼尾栏所在侧，再完成本页复核");
      document.querySelector<HTMLSelectElement>(".fr-overview select")?.focus();
      return;
    }
    const finalEdit: Edit = { ...edit, checked: [true, true, true, true] };
    checkpoint(); setEdit(finalEdit);
    if (await saveEdit(finalEdit, "confirmed")) {
      const next = visiblePages[currentIndex + 1];
      if (next) setPage(next.page);
    }
  };
  const invalid = edit && detail ? quadError(edit.quad, detail.row.width, detail.row.height) : null;
  return <div className="frame-review">
    <header className="fr-header"><a className="fr-back" href="/">← 返回校对</a><span className="fr-progress">{pages.filter(p => p.status === "confirmed").length} / {pages.length} 页已复核</span>
      <label>范围<select value={filter} onChange={e => setFilter(e.target.value)}><option value="all">全部 {pages.length} 页</option><option value="unreviewed">尚未完成</option>{!trainingAudit && <><option value="pending">待复核难页</option><option value="core">核心集</option><option value="challenge">挑战集</option></>}</select></label>
      <button disabled={busy || currentIndex <= 0} onClick={() => navigate(visiblePages[currentIndex - 1].page)}>上一页</button>
      <select aria-label="复核页码" value={page ?? ""} onChange={e => navigate(Number(e.target.value))} disabled={busy}>
        {page !== null && !visiblePages.some(p => p.page === page) && <option value={page}>@{page} · 当前页</option>}
        {visiblePages.map(p => <option key={p.page} value={p.page}>@{p.page} · {tierNames[p.tier]} · {priorityNames[p.audit_priority || ""] || statusNames[p.status]}</option>)}
      </select><button disabled={busy || currentIndex >= visiblePages.length - 1 || !visiblePages.length} onClick={() => navigate(visiblePages[currentIndex + 1].page)}>下一页</button>
      <label>放大<select value={zoom} onChange={e => setZoom(Number(e.target.value))}>{[2, 3, 4, 6, 8].map(z => <option key={z} value={z}>{z}×</option>)}</select></label>
      <button disabled={!history.length || busy} onClick={() => { setEdit(clone(history[history.length - 1])); setHistory(h => h.slice(0, -1)); }}>撤销</button>
      <span className={`fr-status ${invalid ? "is-invalid" : ""}`}>{!edit || !detail ? busy ? "读取中…" : "" : invalid || `${edit.checked.filter(Boolean).length}/4 角已确认 · ${!edit.side ? "待选择鱼尾栏侧" : dirty ? "有未保存修订" : detail.review ? statusNames[detail.review.status] : "尚未保存"}`}</span>
      <button className="fr-primary" disabled={!edit || busy || !!invalid} onClick={() => void finish()}>{busy ? "保存中…" : "完成并下一页"}</button>
    </header>
    {!detail || !edit ? <div className="fr-loading">{busy ? "正在读取原图与角点候选…" : "等待复核数据"}</div> : <main className="fr-layout">
      <aside className="fr-overview"><div className="fr-section-title"><strong>@{page}</strong><span>{tierNames[detail.row.tier]} · {detail.row.split}{detail.row.audit_priority ? ` · ${priorityNames[detail.row.audit_priority]}` : ""}</span></div>
        <svg viewBox={`0 0 ${detail.row.width} ${detail.row.height}`} aria-label="整页内容框预览">
          <image href={`/dataset/images/${detail.row.image}`} width={detail.row.width} height={detail.row.height} />
          <polygon points={edit.quad.map(p => p.join(",")).join(" ")} className="fr-outline" />
          {edit.quad.map((p, i) => <g key={i} className={`fr-overview-point ${active === i ? "selected" : ""}`} onClick={() => { setActive(i); document.querySelector<SVGSVGElement>(`[data-corner="${i}"] .fr-crop`)?.focus(); }}>
            <circle cx={p[0]} cy={p[1]} r={24} /><text x={p[0]} y={p[1] + 7} textAnchor="middle">{i + 1}</text>
          </g>)}
        </svg>
        <p className="fr-policy">取粗框的正文侧内缘，沿正文分隔线排除整条鱼尾栏。鱼尾侧角点允许使用边线延长交点。</p>
        <label>鱼尾栏所在侧<select value={edit.side} onChange={e => { checkpoint(); setEdit({ ...edit, side: e.target.value, checked: [false, false, false, false] }); }}><option value="">请选择</option><option value="left">左侧</option><option value="right">右侧</option></select></label>
        <details><summary>{trainingAudit ? "抽样原因与来源标签" : "原复核说明"}</summary><p>{detail.row.review_note}</p></details>
        <div className="fr-legend"><span className="fr-legend-current">＋ 当前角点</span><span className="fr-legend-candidate">○ 候选／交叉点（靠近显示）</span><span className="fr-legend-quad">— 内容框边线</span></div>
      </aside>
      <div className="fr-work"><div className="fr-corners">{[0, 1, 3, 2].map(i => <Corner key={`${page}-${i}`} index={i} detail={detail} point={edit.quad[i]} quad={edit.quad} checked={edit.checked[i]} aids={detail.aids[i]} zoom={zoom} active={active === i}
        onActive={() => setActive(i)} onStart={checkpoint} onMove={p => update(i, p)} />)}</div>
      </div>
    </main>}
  </div>;
}
