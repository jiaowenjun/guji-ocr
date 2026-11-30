// 原图空格 → 转写缺 * 的位置。逐格位置比对（compareBlankCells）默认两侧版式对齐，缺一格其后全错位；
// 这里改为按阅读序对齐，并用两侧各自的字头／居中标签行作锚点，位移不越过锚点累积。纯函数。
import type { IRDocument, IRLine } from "@/ir/types";
import type { L3Page } from "@/ir/layout3";
import type { ScanGrid } from "./scan-grid";
import { BOOK_OPEN } from "@/parser/inline-tokens";

export interface MissingStarHint {
  /** 在当前编辑缓冲的此 UTF-16 偏移处插入（已退到紧邻的书名开框之前） */
  insertAt: number;
  /** 落点在所有最优对齐中唯一；false 时缺格落在 insertAt..rangeEnd 之间 */
  certain: boolean;
  rangeEnd: number;
  /** 原图空格位置：band 从右数、col 0=左 1=右、row 从上数，均从 0 开始 */
  scan: { band: number; col: number; row: number };
  /** 缺的 * 应插在这个字格之前：渲染页（当前转写）上的字格，对齐时直接得出。坐标口径同 scan */
  cell: { band: number; col: number; row: number };
  /** 同一落点合并的缺格数，点击一次补这么多个 */
  count: number;
}

/** 提示在原图上的身份：删除提示时按它记（同一原图格在继续编辑后不再出现） */
export const cellKey = ({ band, col, row }: MissingStarHint["scan"]) => `${band}:${col}:${row}`;

/** 诊断：锚点配不上的大列，以及每个文字段的对齐概况 */
export interface MissingStarStats {
  unpairedBands: number[];
  stretches: Array<{ cells: number; scan: number; cost: number; hints: number; head: string }>;
}

/** 对齐代价。跳过一个原图空格 = 一处提示（落在义项开头略便宜）。其余取值相互约束：
 *  - 文字对着空格（EXTRA_ON_BLANK）须贵于「多一个字 + 缺一个圈」（DROP + HINT），算法才会把圈报出来；
 *    又不能贵到让算法宁愿挪动一个圈再留一处错配。
 *  - 已有的 * 对着有墨（多为原图漏检了淡记号，MISS_INK）须贵于承认转写多了或少了两三个字，但便宜过
 *    「丢格造成错位」：丢掉一个 * 的代价高于丢一个普通字，算法才不会为了省分把它丢掉、让后面的圈错位。 */
const HINT = 3, HINT_STARTER = 2, DROP = 3, DROP_STAR = 4, MISS_INK = 5, EXTRA_ON_BLANK = 7;
/** 残差防线的下限：一次原图漏检加一处错字不算「整段对不上」，哪怕这段很短 */
const RESIDUAL_FLOOR = 8;
/** 段首段尾多出的有墨原图格、松段端上多出的文字格，按格计的低价。圈注不是转写的内容，但也不能免费——
 *  否则整段文字可以对到原图序列里任意一段没有圈的墨迹窗口上，所有提示都被绕开。 */
const EDGE = 1;
/** 按语的圆圈笔画很细，原图可能判空也可能判有墨，两种状态都算匹配 */
const THIN = new Set(["〇", "○", "◎"]);

type ScanState = "blank" | "ink";
interface TextCell { band: number; row: number; col: number; star: boolean; ch: string; lineId: string; cp: number; orphan: boolean; starter: boolean }
interface ScanCell { state: ScanState; pos: MissingStarHint["scan"]; orphan: boolean; edge: boolean }
/** 连续的锚点行 [start, end)；centered 表示含居中小字（古文标签） */
export interface BarrierGroup { start: number; end: number; centered?: boolean }
interface ModelBand { groups: BarrierGroup[]; cells: TextCell[] }
interface ScanBand { groups: BarrierGroup[]; blank: Set<string> }
interface Candidate { i: number; offset: number; cell: MissingStarHint["cell"]; certain: boolean; rangeEnd: number; scanPos: MissingStarHint["scan"] }

function toGroups(rows: number[], centered: (row: number) => boolean): BarrierGroup[] {
  const groups: BarrierGroup[] = [];
  for (const row of [...rows].sort((a, b) => a - b)) {
    const last = groups.at(-1);
    if (last && last.end === row) { last.end = row + 1; if (centered(row)) last.centered = true; }
    else groups.push({ start: row, end: row + 1, ...(centered(row) ? { centered: true } : {}) });
  }
  return groups;
}

/** 渲染侧（当前转写）某大列的锚点行与小字格，小字格按阅读序（右小列自上而下，再左小列） */
function modelBand(page: L3Page, band: number): ModelBand {
  const { largeRows, rowCap } = page.config;
  const barrier: number[] = [], centeredRows: number[] = [];
  const cells: TextCell[] = [];
  const items = [...page.bands[band].items].sort((a, b) => a.r - b.r || b.c - a.c);
  for (const item of items) {
    if (item.kind === "large") {
      for (let row = item.r; row < item.r + largeRows; row++) barrier.push(row);
      continue;
    }
    if (item.halfShift) {
      for (let row = item.r; row < item.r + item.cells.length; row++) { barrier.push(row); centeredRows.push(row); }
      continue;
    }
    item.cells.forEach((ch, k) => {
      if (item.r + k < rowCap) cells.push({ band, row: item.r + k, col: item.c, star: ch !== "" && !ch.trim(), ch, lineId: item.lineId, cp: item.rawRanges[k][0], orphan: false, starter: false });
    });
  }
  const centered = new Set(centeredRows);
  return { groups: toGroups(barrier, (row) => centered.has(row)), cells };
}

function scanBand(scan: ScanGrid, band: number): ScanBand | null {
  const large = scan.large_rows?.[band], centered = scan.centered_rows?.[band];
  if (!scan.bands[band] || !large || !centered) return null;
  const centeredSet = new Set(centered);
  return {
    groups: toGroups([...large, ...centered], (row) => centeredSet.has(row)),
    blank: new Set(scan.blank_cells.filter((cell) => cell.band === band).map(({ col, row }) => `${col}:${row}`)),
  };
}

/** 某大列两侧的锚点行组（诊断用）；原图侧缺数据时 scan 为 null。 */
export function barrierGroups(page: L3Page, scan: ScanGrid, band: number): { model: BarrierGroup[]; scan: BarrierGroup[] | null } {
  return { model: modelBand(page, band).groups, scan: scanBand(scan, band)?.groups ?? null };
}

/** 逐带按顺序配对锚点：组数相同即可。各组行数与位置可以不同——缺格使字头下移、原图多一个叠放字头、
 *  圈注是否算进锚点，都不改变两侧各自区段的起止；组数不同说明漏了字头或原图多检出，不配。 */
function paired(model: BarrierGroup[], scan: BarrierGroup[]): boolean {
  return model.length === scan.length;
}

function pairCost(cell: TextCell, state: ScanState): number {
  if (!cell.ch || THIN.has(cell.ch)) return 0;
  if (cell.star) return state === "blank" ? 0 : MISS_INK;
  return state === "ink" ? 0 : EXTRA_ON_BLANK;
}

export function hintTitle(hint: MissingStarHint): string {
  const { band, col, row } = hint.scan;
  const where = `右起第${band + 1}大列 · ${col ? "右" : "左"}小列 · 第${row + 1}行`;
  return hint.certain
    ? `原图此格为空，转写缺 ${hint.count > 1 ? `${hint.count} 个` : "一个"} *（${where}）—— 左键补上，右键删除提示`
    : `原图此格为空，转写缺一个 *，落点在此区间内不能确定（${where}）—— 左键补在区间开头（补后核对位置），右键删除提示`;
}

type Loose = { start: boolean; end: boolean };

/** 一段文字格与原图格的对齐代价表：前向 f[i][j] = text[0..i) 对 scan[0..j) 的最小代价，
 *  后向 g = 从 (i, j) 到段尾的最小代价。
 *  段首段尾多出的有墨原图格只值 EDGE：注文紧贴字头时，圈注、夹注落在原图锚点行之外，它们不是转写的内容。
 *  loose 段端（页边、配不上的大列旁）上多出的文字格也只值 EDGE：两侧截断点本来就不重合。
 *  收费而不是免费，整段丢弃就比任何真实对齐都贵，「随便挪一格」也要花两格的 EDGE。 */
function tables(text: TextCell[], scan: ScanCell[], loose: Loose) {
  const n = text.length, m = scan.length, W = m + 1;
  const f = new Int32Array((n + 1) * W), g = new Int32Array((n + 1) * W);
  // 孤儿格：落在对侧锚点行之内、本侧却没有对应内容的格子，跳过不计分，也永不是提示
  const dropText = (i: number, atLooseEnd: boolean) =>
    Math.min(text[i].orphan ? 0 : text[i].star ? DROP_STAR : DROP, atLooseEnd ? EDGE : Infinity);
  // 段首段尾只有多出的有墨格降价；空格不降，免得「提前收尾」把段尾的真圈变成不要钱的尾格
  const dropScan = (i: number, j: number, atEdge: boolean) => {
    if (scan[j].orphan) return 0;
    if (scan[j].state === "ink") return atEdge ? EDGE : DROP;
    return text[i]?.starter ? HINT_STARTER : HINT;
  };
  for (let j = 1; j <= m; j++) f[j] = f[j - 1] + dropScan(0, j - 1, true);
  for (let i = 1; i <= n; i++) {
    f[i * W] = f[(i - 1) * W] + dropText(i - 1, loose.start);
    for (let j = 1; j <= m; j++) {
      f[i * W + j] = Math.min(f[(i - 1) * W + j - 1] + pairCost(text[i - 1], scan[j - 1].state),
        f[i * W + j - 1] + dropScan(i, j - 1, false), f[(i - 1) * W + j] + dropText(i - 1, false));
    }
  }
  for (let j = m - 1; j >= 0; j--) g[n * W + j] = dropScan(n, j, true) + g[n * W + j + 1];
  for (let i = n - 1; i >= 0; i--) {
    g[i * W + m] = dropText(i, loose.end) + g[(i + 1) * W + m];
    for (let j = m - 1; j >= 0; j--) {
      g[i * W + j] = Math.min(pairCost(text[i], scan[j].state) + g[(i + 1) * W + j + 1],
        dropScan(i, j, false) + g[i * W + j + 1], dropText(i, false) + g[(i + 1) * W + j]);
    }
  }
  return { f, g, W, dropText, dropScan };
}

/** 一段（两个已配对锚点之间的文字，或页边与锚点之间）的阅读序对齐；落点确定的缺格记入 out。 */
function alignStretch(text: TextCell[], scan: ScanCell[], offsets: number[], out: Candidate[],
  stats: MissingStarStats | undefined, loose: Loose): void {
  const n = text.length, m = scan.length;
  const head = text.slice(0, 6).map((cell) => cell.ch).join("");
  if (!n || !m) return;
  const { f, g, W, dropText, dropScan } = tables(text, scan, loose);
  const row = (i: number) => i * W;
  // 终点不必落在 (n, m)：文字用尽后其余有墨的原图格只值 EDGE；松段尾上原图用尽后余下的文字格也只值 EDGE
  let opt = f[row(n) + m], ei = n, ej = m;
  for (let j = 0; j < m; j++) if (f[row(n) + j] + g[row(n) + j] < opt) { opt = f[row(n) + j] + g[row(n) + j]; ej = j; }
  if (loose.end) for (let i = 0; i < n; i++) if (f[row(i) + m] + g[row(i) + m] < opt) { opt = f[row(i) + m] + g[row(i) + m]; ei = i; ej = m; }
  const report = (hints: number) => stats?.stretches.push({ cells: n, scan: m, cost: opt, hints, head });
  // 回溯一条最优对齐；residual 是最优代价里提示与段端低价之外的余数，用来识别「这段文字与原图对不上」
  const matched = new Uint8Array(n);
  const skipped: Array<{ j: number; i: number }> = [];
  let residual = opt, i = ei, j = ej;
  for (let k = ej; k < m; k++) residual -= dropScan(n, k, true); // 段尾多出的原图格
  for (let k = ei; k < n; k++) residual -= dropText(k, true); // 松段尾多出的文字格
  while (i > 0 && j > 0) {
    const cur = f[row(i) + j];
    if (cur === f[row(i - 1) + j - 1] + pairCost(text[i - 1], scan[j - 1].state)) { matched[i - 1] = 1; i--; j--; continue; }
    if (cur === f[row(i) + j - 1] + dropScan(i, j - 1, false)) {
      if (scan[j - 1].state === "blank" && !scan[j - 1].orphan && !scan[j - 1].edge) skipped.push({ j: j - 1, i });
      residual -= dropScan(i, j - 1, false);
      j--;
      continue;
    }
    residual -= dropText(i - 1, j === m && loose.end);
    i--;
  }
  if (i === 0) for (let k = 0; k < j; k++) residual -= dropScan(0, k, true); // 段首多出的原图格
  for (; i > 0; i--) residual -= dropText(i - 1, loose.start); // 段首多出的文字格
  // 残差过大说明这段文字与原图对不上（缺字、错页），不出提示；
  // 缺格数超过文字的四分之一同样不可信（正常条目的分隔圈约占 5–15%），多半是近乎空白的页上版框没对准
  if (!skipped.length || residual > Math.max(RESIDUAL_FLOOR, Math.max(n, m) * 0.15) ||
      skipped.length > Math.max(2, n * 0.25)) { report(0); return; }
  // 只收两侧都有已配对文字的内部空格：段首段尾的空格是截断或字头前的留白，不是缺格
  let first = -1, last = -1;
  for (let k = 0; k < n; k++) if (matched[k]) { if (first < 0) first = k; last = k; }
  const before = out.length;
  for (const { j } of skipped) {
    // 该原图空格在所有最优对齐里的落点：跳过 scan[j] 这一步处于最优路径上
    const spots: number[] = [];
    for (let i = first + 1; i <= last; i++) {
      if (offsets[i] >= 0 && f[row(i) + j] + dropScan(i, j, false) + g[row(i) + j + 1] === opt) spots.push(i);
    }
    if (!spots.length) continue;
    const lo = spots[0], hi = spots.at(-1)!;
    // 各落点之间只有占位时，补在哪一侧版式相同
    const at = text[lo];
    out.push({
      i: lo, offset: offsets[lo], cell: { band: at.band, col: at.col, row: at.row },
      certain: spots.length === 1 || text.slice(lo, hi).every((cell) => cell.star), rangeEnd: offsets[hi], scanPos: scan[j].pos,
    });
  }
  report(out.length - before);
}

export function findMissingStars(doc: IRDocument, page: L3Page, scan: ScanGrid, text: string,
  stats?: MissingStarStats): MissingStarHint[] {
  const { config } = page;
  if (config.expectedBands !== 8 || config.smallColumnsPerBand !== 2 || config.rowCap !== 24 ||
      config.largeCols !== 2 || config.largeRows !== 2) return [];
  const lines = new Map<string, IRLine>();
  for (const band of doc.pages.find((p) => p.no === page.no)?.bands ?? []) for (const line of band.lines) lines.set(line.id, line);
  // 文字格自身的源码偏移
  const ownOffset = (cell: TextCell) => lines.get(cell.lineId)?.cpSrcs?.[cell.cp] ?? -1;
  // 紧邻的书名开框（【 或未归一的 〔）归到 * 之后，保证 * 落在框外
  const sourceOf = (cell: TextCell) => {
    let at = ownOffset(cell);
    while (at > 0 && BOOK_OPEN.includes(text[at - 1])) at--;
    return at;
  };
  // 分隔圈后面几乎总是另起一个义项：又／叶／姓／通／同／按语，或一个书名。只是弱先验（代价略低），不是规则
  const isStarter = (cell: TextCell) => {
    const at = ownOffset(cell);
    return ("又叶姓通同亦".includes(cell.ch) && cell.ch !== "") || THIN.has(cell.ch) || (at > 0 && BOOK_OPEN.includes(text[at - 1]));
  };
  const candidates: Candidate[] = [];
  let cells: TextCell[] = [], seq: ScanCell[] = [];
  let looseStart = true; // 页首
  const flush = (looseEnd: boolean) => {
    const offsets = cells.map(sourceOf);
    cells.forEach((cell) => { cell.starter = isStarter(cell); });
    alignStretch(cells, seq, offsets, candidates, stats, { start: looseStart, end: looseEnd });
    cells = []; seq = [];
  };
  for (let band = 0; band < page.bands.length && band < config.expectedBands; band++) {
    const model = modelBand(page, band), found = scanBand(scan, band);
    // 配不上的大列（漏了字头或原图多检出）：两侧的文字段在此松截断
    if (!found || !paired(model.groups, found.groups)) { stats?.unpairedBands.push(band); flush(true); looseStart = true; continue; }
    // 孤儿行：把两侧的第 j 个锚点对齐（顶对齐或底对齐，取位移小者）之后，仍只被一侧划作锚点的行。
    // 锚点只是整体下移（原图这个大列顶部还有上一条的几个字）时两侧等高，没有孤儿行；圈注、居中标签
    // 占几行两侧可以不一样，多出来的那行一侧是锚点、另一侧却有格——那些格没有对应内容。
    const orphanRows = (j: number) => {
      if (j < 0 || j >= model.groups.length) return { shift: 0, modelOnly: new Set<number>(), scanOnly: new Set<number>() };
      const m = model.groups[j], g = found.groups[j];
      const shift = Math.abs(m.start - g.start) <= Math.abs(m.end - g.end) ? m.start - g.start : m.end - g.end;
      const modelOnly = new Set<number>(), scanOnly = new Set<number>();
      for (let r = m.start; r < m.end; r++) if (!(r >= g.start + shift && r < g.end + shift)) modelOnly.add(r);
      for (let r = g.start + shift; r < g.end + shift; r++) if (!(r >= m.start && r < m.end)) scanOnly.add(r);
      return { shift, modelOnly, scanOnly };
    };
    // 大列底部两小列同时为空的连续区块是未排字区，不参与对齐
    let unusedFrom = config.rowCap;
    for (let r = config.rowCap - 1; r >= 0 && [1, 0].every((col) => found.blank.has(`${col}:${r}`)); r--) unusedFrom = r;
    if (config.rowCap - unusedFrom < 2) unusedFrom = config.rowCap;
    for (let k = 0; ; k++) {
      const mStart = k ? model.groups[k - 1].end : 0, mEnd = k < model.groups.length ? model.groups[k].start : config.rowCap;
      const sStart = k ? found.groups[k - 1].end : 0, sEnd = k < found.groups.length ? found.groups[k].start : config.rowCap;
      const [before, after] = [k - 1, k].map(orphanRows);
      for (const cell of model.cells) if (cell.row >= mStart && cell.row < mEnd) {
        cells.push({ ...cell, orphan: (k > 0 && before.scanOnly.has(cell.row)) || (k < model.groups.length && after.scanOnly.has(cell.row)) });
      }
      for (const col of [1, 0]) for (let r = sStart; r < sEnd; r++) {
        if (r >= unusedFrom) continue;
        seq.push({
          state: found.blank.has(`${col}:${r}`) ? "blank" : "ink", pos: { band, col, row: r },
          orphan: (k > 0 && before.modelOnly.has(r + before.shift)) || (k < model.groups.length && after.modelOnly.has(r + after.shift)),
          // 阅读序上紧贴锚点的一格不会是分隔圈：注文不以圈开头（锚点后右小列的第一格），
          // 字头前也不以圈收尾（锚点前左小列的最后一格）。右小列的底格后面还有左小列，照常可以是圈。
          edge: (k > 0 && col === 1 && r === sStart) || (k < model.groups.length && col === 0 && r === sEnd - 1),
        });
      }
      if (k >= model.groups.length) break; // 末段跨入下一大列
      flush(false); // 已配对的锚点两侧严格
      looseStart = false;
    }
  }
  flush(true); // 页尾
  // 密度：10 个文字格内超过 2 个提示，多半是大段对不上被拆成了一串假缺格
  candidates.sort((a, b) => a.i - b.i);
  for (let k = 0; k < candidates.length; k++) {
    let end = k;
    while (end + 1 < candidates.length && candidates[end + 1].i < candidates[k].i + 10) end++;
    if (end - k >= 2) for (let l = k; l <= end; l++) candidates[l].certain = false;
  }
  const merged = new Map<string, MissingStarHint>();
  for (const c of candidates) {
    const key = `${c.certain}:${c.offset}:${c.rangeEnd}`;
    const hint = merged.get(key);
    if (hint) hint.count++;
    else merged.set(key, { insertAt: c.offset, cell: c.cell, certain: c.certain, rangeEnd: c.rangeEnd, scan: c.scanPos, count: 1 });
  }
  return [...merged.values()].sort((a, b) => a.insertAt - b.insertAt);
}
