// 圈注预览：转写里还没有的圈注，在渲染图（矩阵）和编辑器里先画出来。
// 渲染图排的不是当前文本，而是「把未录的圈注都补上之后」的页面：圈注各占一个大字格，字头顺次下移，与补上之后的版面
// 一致，确认时版面不再跳动。这份假文本只给渲染图用，不进编辑器；光标定位、缺 * 的落点在两套偏移之间换算（at / back）。
// 编辑器里在插入位置画补上去的源码。左键补上、右键删除沿用原图侧的两个回调，三处行为一致。纯函数。
import type { IRDocument, IRLine } from "@/ir/types";
import type { L3LargeItem, L3Page } from "@/ir/layout3";
import { getPageFrame } from "@/ir/page-frame";
import type { CellHint } from "@/components/matrix/MatrixPages";
import type { InlineHint } from "@/components/editor/inline-hints";
import { ringTitle, type RingHint } from "./circled-labels";

/** 提示在页面上的身份（右键删除时按它记）：同一个圈在继续编辑后插入位置会变 */
export const ringKey = ({ band, x, y }: RingHint["ring"]) => `ring:${band}:${x}:${y}`;

/** 环里的标签：读不出的、余画还没查到的都是 ?（与原图侧的圈同一写法） */
export const ringLabel = (hint: RingHint) => (hint.withheld ? "?" : hint.ring.label ?? "?");

/** 假文本里的一个预览圈注：插在真实文本的 from 处，占假文本的 [at, at + length) */
export interface RingGhost {
  key: string;
  hint: RingHint;
  from: number;
  at: number;
  length: number;
}

export interface RingPreview {
  /** 假文本：当前文本加上未录的圈注 */
  text: string;
  ghosts: readonly RingGhost[];
  /** 真实文本的偏移 → 假文本的偏移。正好停在某个圈注插入点的，算在圈注之前 */
  at(pos: number): number;
  /** 假文本的偏移 → 真实文本的偏移。落在预览圈注里的，回到它的插入位置 */
  back(pos: number): number;
}

/** 给渲染图排版用的假文本：把未录的圈注（已录的、已补了空 #() 的、找不到落点的除外）各插到它的位置上。
 *  同一位置的几个按叠放次序自上而下；没有要补的返回 null（渲染图就排当前文本） */
export function ringPreview(text: string, hints: readonly RingHint[]): RingPreview | null {
  const pending = hints
    .filter((hint) => !hint.done && !hint.open && hint.insertAt !== null)
    .sort((a, b) => a.insertAt! - b.insertAt! || a.stack - b.stack);
  if (!pending.length) return null;
  const ghosts: RingGhost[] = [];
  let out = "", copied = 0, shift = 0;
  for (const hint of pending) {
    const from = hint.insertAt!;
    // 读不出标签的圈在假文本里写一个占位字：空的 #() 是 ( ) 两个大字，会占两格
    const insert = hint.insert.trim() === "#()" ? hint.insert.replace("()", "(○)") : hint.insert;
    out += text.slice(copied, from) + insert;
    copied = from;
    ghosts.push({ key: ringKey(hint.ring), hint, from, at: from + shift, length: insert.length });
    shift += insert.length;
  }
  return {
    text: out + text.slice(copied),
    ghosts,
    at(pos) {
      return pos + ghosts.reduce((sum, ghost) => sum + (ghost.from < pos ? ghost.length : 0), 0);
    },
    back(pos) {
      let real = pos;
      for (const ghost of ghosts) {
        if (pos <= ghost.at) break;
        if (pos < ghost.at + ghost.length) return ghost.from;
        real -= ghost.length;
      }
      return real;
    },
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

/** 预览圈注落在渲染图上的样子：盖在它自己那一格上的环（版框小格坐标，与空格对照同一坐标系），以及它在版式里的
 *  元素——渲染图不为这些元素画真实的环，环由提示按钮画。被版框裁掉、放不下一整格的不画 */
export function ringShown(preview: RingPreview, page: L3Page, doc: IRDocument): { cells: CellHint[]; circles: Set<string> } {
  const items = ringGhostItems(preview, page, doc);
  const { cols, rows, colOffset } = getPageFrame(page);
  const { largeCols, largeRows } = page.config;
  const cells: CellHint[] = [], circles = new Set<string>();
  for (const ghost of preview.ghosts) {
    const found = items.get(ghost.key);
    if (!found) continue;
    circles.add(found.item.elId);
    const left = page.colStarts[found.band] + colOffset + found.item.c;
    const colStart = Math.max(0, left), colEnd = Math.min(cols, left + largeCols);
    const rowStart = Math.max(0, found.item.r), rowEnd = Math.min(rows, found.item.r + largeRows);
    if (colEnd - colStart < largeCols || rowEnd - rowStart < largeRows) continue;
    cells.push({ key: ghost.key, title: ringTitle(ghost.hint), uncertain: !ghost.hint.certain, label: ringLabel(ghost.hint), colStart, colEnd, rowStart, rowEnd });
  }
  return { cells, circles };
}

/** 编辑器行内提示：在插入位置显示补上去的源码 #(标签)。标签读不出、与字头余画对不上、或余画还没查到而落点拿不准的，
 *  补的是空的 #()，插入后光标放进括号里。已录的、已经补了空 #() 的、找不到落点的没有 */
export function ringInlineHint(hint: RingHint): InlineHint | null {
  if (hint.done || hint.open || hint.insertAt === null) return null;
  return {
    id: ringKey(hint.ring), pos: hint.insertAt, title: ringTitle(hint), insert: hint.insert, uncertain: !hint.certain, ring: true,
    ...(hint.insert.trim() === "#()" ? { caret: hint.insert.indexOf(")") } : {}),
  };
}
