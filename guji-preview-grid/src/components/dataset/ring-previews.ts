// 渲染图排的不是当前文本，而是「把未录的圈注、缺的 * 都补上之后」的页面：圈注各占一个大字格、* 各占一个小字格，后面
// 的字顺次下移，与补上之后的版面一致，确认时版面不再跳动。这里管三样：假文本怎么拼（ringPreview 补圈注、starPreview
// 补 *，后者套在前者上面）、真实文本与假文本的偏移怎么换算（at / back），以及预览的圈注和 * 落在版式的哪一格
// （ringShown / starCells）。假文本只给渲染图用，不进编辑器：光标定位、缺 * 的落点、页尾候选字、空格对照都在它上面算，
// 再换算回真实偏移；编辑器里另在插入位置画补上去的源码（ringInlineHint）。
// 左键补上、右键删除沿用原图侧的两个回调，三处行为一致。纯函数。
import type { IRDocument, IRLine } from "@/ir/types";
import type { L3LargeItem, L3Page } from "@/ir/layout3";
import { getPageFrame } from "@/ir/page-frame";
import type { CellHint } from "@/components/matrix/MatrixPages";
import type { InlineHint } from "@/components/editor/inline-hints";
import { cellKey, hintTitle, type MissingStarHint } from "./missing-stars";
import { ringTitle, type RingHint } from "./circled-labels";

/** 提示在页面上的身份（右键删除时按它记）：同一个圈在继续编辑后插入位置会变 */
export const ringKey = ({ band, x, y }: RingHint["ring"]) => `ring:${band}:${x}:${y}`;

/** 环里的标签：读不出的、余画还没查到的都是 ?（与原图侧的圈同一写法） */
export const ringLabel = (hint: RingHint) => (hint.withheld ? "?" : hint.ring.label ?? "?");

/** 一层预览：往当前文本里插了几段字之后的假文本，以及它与当前文本的偏移换算 */
export interface Preview {
  text: string;
  /** 当前文本的偏移 → 假文本的偏移。正好停在某个插入点的，算在插进去的字之前 */
  at(pos: number): number;
  /** 假文本的偏移 → 当前文本的偏移。落在插进去的字里的，回到它的插入位置 */
  back(pos: number): number;
}

/** 插进去的一段字：插在当前文本的 from 处，占假文本的 [at, at + length) */
export interface Inserted {
  from: number;
  at: number;
  length: number;
}

interface Insertion { from: number; insert: string }

/** 按次序把几段字插进文本。edits 已按 from 排好，同一处的按给定次序（后面的接在前面的后面）；没有要插的返回 null */
function insertAll(text: string, edits: readonly Insertion[]): { text: string; inserted: Inserted[] } | null {
  if (!edits.length) return null;
  const inserted: Inserted[] = [];
  let out = "", copied = 0, shift = 0;
  for (const { from, insert } of edits) {
    out += text.slice(copied, from) + insert;
    copied = from;
    inserted.push({ from, at: from + shift, length: insert.length });
    shift += insert.length;
  }
  return { text: out + text.slice(copied), inserted };
}

function previewOf(text: string, inserted: readonly Inserted[]): Preview {
  return {
    text,
    at(pos) {
      return pos + inserted.reduce((sum, spot) => sum + (spot.from < pos ? spot.length : 0), 0);
    },
    back(pos) {
      let real = pos;
      for (const spot of inserted) {
        if (pos <= spot.at) break;
        if (pos < spot.at + spot.length) return spot.from;
        real -= spot.length;
      }
      return real;
    },
  };
}

/** 不插任何字的一层：换算是恒等的 */
const NONE: Preview = { text: "", at: (pos) => pos, back: (pos) => pos };

/** 两层套起来：outer 的文本里已经含 inner 插进去的字。给的是最外层文本与真实文本之间的换算 */
export function through(inner: Preview | null, outer: Preview | null): Preview {
  if (!inner) return outer ?? NONE;
  if (!outer) return inner;
  return {
    text: outer.text,
    at: (pos) => outer.at(inner.at(pos)),
    back: (pos) => inner.back(outer.back(pos)),
  };
}

// ---- 圈注的预览

/** 假文本里的一个预览圈注：插在它所在那层文本的 from 处，占假文本的 [at, at + length) */
export interface RingGhost extends Inserted {
  key: string;
  hint: RingHint;
}

export interface RingPreview extends Preview {
  ghosts: readonly RingGhost[];
}

/** 读不出标签的圈在假文本里写一个占位字：空的 #() 是 ( ) 两个大字，会占两格 */
const placeholder = (insert: string) => (insert.trim() === "#()" ? insert.replace("()", "(○)") : insert);

/** 补圈注的假文本：把未录的圈注（已录的、已补了空 #() 的、找不到落点的除外）各插到它的位置上。
 *  同一位置的几个按叠放次序自上而下；没有要补的返回 null */
export function ringPreview(text: string, hints: readonly RingHint[]): RingPreview | null {
  const pending = hints
    .filter((hint) => !hint.done && !hint.open && hint.insertAt !== null)
    .sort((a, b) => a.insertAt! - b.insertAt! || a.stack - b.stack);
  const made = insertAll(text, pending.map((hint) => ({ from: hint.insertAt!, insert: placeholder(hint.insert) })));
  if (!made) return null;
  return {
    ...previewOf(made.text, made.inserted),
    ghosts: made.inserted.map((spot, k) => ({ ...spot, key: ringKey(pending[k].ring), hint: pending[k] })),
  };
}

/** 圈注预览再套上一层（* 的预览）：环的位置与两个换算都改成最外层文本的坐标 */
export function liftRings(rings: RingPreview, outer: Preview | null): RingPreview {
  if (!outer) return rings;
  return {
    text: outer.text,
    at: (pos) => outer.at(rings.at(pos)),
    back: (pos) => rings.back(outer.back(pos)),
    ghosts: rings.ghosts.map((ghost) => ({ ...ghost, at: outer.at(ghost.at) })),
  };
}

/** 版式里的大字 → 源码偏移（假文本的）：只看版式排出来的大字，越出版框没排的不算 */
const sourceOf = (item: L3LargeItem, lines: Map<string, IRLine>) => lines.get(item.lineId)?.cpSrcs?.[item.cpStart];

/** 每个预览圈注在版式里占的大字：大列序号与那个大字条目 */
export function ringGhostItems(preview: RingPreview, page: L3Page, doc: IRDocument): Map<string, { band: number; item: L3LargeItem }> {
  const lines = new Map<string, IRLine>();
  for (const band of doc.pages.find((p) => p.no === page.no)?.bands ?? []) for (const line of band.lines) lines.set(line.id, line);
  const out = new Map<string, { band: number; item: L3LargeItem }>();
  page.bands.forEach(({ items }, band) => {
    for (const item of items) {
      if (item.kind !== "large") continue;
      const at = sourceOf(item, lines);
      const ghost = at === undefined ? undefined : preview.ghosts.find((g) => g.at <= at && at < g.at + g.length);
      if (ghost) out.set(ghost.key, { band, item });
    }
  });
  return out;
}

/** 大列里的一块 → 版框小格（页面左到右、上到下，从 0 起）。left 是大列内的列号：半格居中的（x.5）横跨两小列各半 */
function frameBox(page: L3Page, band: number, left: number, row: number, width = 1, height = 1) {
  const { cols, rows, colOffset } = getPageFrame(page);
  const base = page.colStarts[band];
  if (base === undefined) return null; // 页面上没有这一大列
  const start = base + colOffset + left;
  const colStart = Math.max(0, Math.floor(start)), colEnd = Math.min(cols, Math.ceil(start + width));
  const rowStart = Math.max(0, row), rowEnd = Math.min(rows, row + height);
  return colStart < colEnd && rowStart < rowEnd ? { colStart, colEnd, rowStart, rowEnd } : null;
}

/** 预览圈注落在渲染图上的样子：盖在它自己那一格上的环（版框小格坐标，与空格对照同一坐标系），以及它在版式里的
 *  元素——渲染图不为这些元素画真实的环，环由提示按钮画。被版框裁掉、放不下一整格的不画 */
export function ringShown(preview: RingPreview, page: L3Page, doc: IRDocument): { cells: CellHint[]; circles: Set<string> } {
  const items = ringGhostItems(preview, page, doc);
  const { largeCols, largeRows } = page.config;
  const cells: CellHint[] = [], circles = new Set<string>();
  for (const ghost of preview.ghosts) {
    const found = items.get(ghost.key);
    if (!found) continue;
    circles.add(found.item.elId);
    const box = frameBox(page, found.band, found.item.c, found.item.r, largeCols, largeRows);
    // 环要一整格才放得下
    if (!box || box.colEnd - box.colStart < largeCols || box.rowEnd - box.rowStart < largeRows) continue;
    cells.push({ key: ghost.key, title: ringTitle(ghost.hint), uncertain: !ghost.hint.certain, label: ringLabel(ghost.hint), ...box });
  }
  return { cells, circles };
}

// ---- 缺 * 的预览

export interface StarPreview extends Preview {
  /** 供的提示，次序与 spots 对应（insertAt 是这一层所用文本的坐标） */
  hints: readonly MissingStarHint[];
  /** 每个提示补进去的 *：spots[k] 对应 hints[k] */
  spots: readonly Inserted[];
}

/** 补 * 的假文本：每个提示在它的落点上补上缺的 *（落点不确定的补在候选区间的开头，与点击一样）。没有要补的返回 null */
export function starPreview(text: string, hints: readonly MissingStarHint[]): StarPreview | null {
  const ordered = hints.map((hint, k) => ({ hint, k })).sort((a, b) => a.hint.insertAt - b.hint.insertAt || a.k - b.k);
  const made = insertAll(text, ordered.map(({ hint }) => ({ from: hint.insertAt, insert: "*".repeat(hint.count) })));
  if (!made) return null;
  const spots: Inserted[] = [];
  ordered.forEach(({ k }, i) => { spots[k] = made.inserted[i]; });
  return { ...previewOf(made.text, made.inserted), hints, spots };
}

/** 版式里的每个小字格：格内第一个源码字符的偏移 → 所在位置。半格居中的一组字，每个字都横跨大列的两小列 */
function smallCells(page: L3Page, doc: IRDocument): Map<number, { band: number; left: number; row: number }> {
  const lines = new Map<string, IRLine>();
  for (const band of doc.pages.find((p) => p.no === page.no)?.bands ?? []) for (const line of band.lines) lines.set(line.id, line);
  const out = new Map<number, { band: number; left: number; row: number }>();
  page.bands.forEach(({ items }, band) => {
    for (const item of items) {
      if (item.kind !== "run") continue;
      item.rawRanges.forEach(([cp], k) => {
        const from = lines.get(item.lineId)?.cpSrcs?.[cp];
        if (from !== undefined) out.set(from, { band, left: item.c + (item.halfShift ?? 0), row: item.r + k });
      });
    }
  });
  return out;
}

/** 缺的 * 落在渲染图上的格：* 自己的那一小格，环里是 *。同一个提示的几个 * 紧挨着连排的，一并盖住（每格一个 *）；
 *  分开排的只盖第一个。星号是被版框裁掉的不画 */
export function starCells(preview: StarPreview, page: L3Page, doc: IRDocument): CellHint[] {
  const cells = smallCells(page, doc);
  const out: CellHint[] = [];
  preview.hints.forEach((hint, k) => {
    const spot = preview.spots[k], first = cells.get(spot.at);
    const box = first && frameBox(page, first.band, first.left, first.row);
    if (!first || !box) return;
    let count = 1;
    for (; count < hint.count; count++) {
      const next = cells.get(spot.at + count);
      const below = next && frameBox(page, next.band, next.left, next.row);
      if (!below || below.colStart !== box.colStart || below.colEnd !== box.colEnd || below.rowStart !== box.rowEnd) break;
      box.rowEnd = below.rowEnd;
    }
    out.push({ key: cellKey(hint.scan), title: hintTitle(hint), uncertain: !hint.certain, star: count, ...box });
  });
  return out;
}

// ---- 编辑器里的预览

/** 编辑器行内提示：在插入位置显示补上去的源码 #(标签)。标签读不出、与字头余画对不上、或余画还没查到而落点拿不准的，
 *  补的是空的 #()，插入后光标放进括号里。已录的、已经补了空 #() 的、找不到落点的没有 */
export function ringInlineHint(hint: RingHint): InlineHint | null {
  if (hint.done || hint.open || hint.insertAt === null) return null;
  return {
    id: ringKey(hint.ring), pos: hint.insertAt, title: ringTitle(hint), insert: hint.insert, uncertain: !hint.certain, ring: true,
    ...(hint.insert.trim() === "#()" ? { caret: hint.insert.indexOf(")") } : {}),
  };
}
