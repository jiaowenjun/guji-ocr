// 卷部大纲：清单里每一页属于哪一卷、哪一部（数据来自 kangxi_outline.py，按「卷·部」并成段）。
// 这里是给跳页面板和缩略图用的整理与查找，纯函数。
import { xOfPage } from "./page-minimap";

/** 大纲的一段：从 page 起到下一段之前都是这一卷、这一部 */
export interface OutlineSegment {
  page: number;
  juan: string;
  radical: string;
}

/** 清单范围内连续的同卷各段：这一卷在清单里的起止页，和它下面的部 */
export interface OutlineJuan {
  name: string;
  /** 清单里这一卷的头一页（清单从卷中间开始时就是清单的第一页） */
  first: number;
  /** 清单里这一卷的最后一页（下一卷头一页的前一页；最后一卷到清单末页） */
  last: number;
  parts: OutlineSegment[];
}

export interface PagePart {
  juan: string;
  radical: string;
}

/** 页所在的段；page 在头一段之前也算头一段（清单从一卷中间开始） */
export function segmentAt(segments: readonly OutlineSegment[], page: number): OutlineSegment | null {
  let lo = 0;
  let hi = segments.length - 1;
  let found: OutlineSegment | null = null;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (segments[mid].page <= page) {
      found = segments[mid];
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return found;
}

/** 页所在的卷、部 */
export function locate(segments: readonly OutlineSegment[] | null, page: number): PagePart | null {
  const seg = segments && segmentAt(segments, page);
  return seg ? { juan: seg.juan, radical: seg.radical } : null;
}

/** 「卯集中 · 心部」 */
export const partLabel = (part: PagePart) => `${part.juan} · ${part.radical}部`;

/** 页说明「@页 · 状态」后面接的卷部；没有大纲就只有前两项 */
export function describePage(entry: { page: number }, statusLabel: string, segments: readonly OutlineSegment[] | null): string {
  const part = locate(segments, entry.page);
  const head = `@${entry.page} · ${statusLabel}`;
  return part ? `${head} · ${partLabel(part)}` : head;
}

/** 卷名属于哪一集：「子集上」→ 子，「補遺 亥集」→ 亥 */
export const jiOf = (juan: string) => (juan.includes(" ") ? juan.slice(juan.lastIndexOf(" ") + 1).replace("集", "") : juan[0]);

/** 清单范围 [first, last] 里的卷，按出现先后。整段都在范围之外的不要；跨进范围的段从范围的边上起 */
export function juansOf(segments: readonly OutlineSegment[], first: number, last: number): OutlineJuan[] {
  const juans: OutlineJuan[] = [];
  for (const [n, seg] of segments.entries()) {
    if (seg.page > last) break;
    if ((segments[n + 1]?.page ?? Infinity) <= first) continue; // 到下一段之前就结束了：整段在清单开头之前
    const start = Math.max(seg.page, first);
    const part = start === seg.page ? seg : { ...seg, page: start };
    const cur = juans[juans.length - 1];
    if (cur && cur.name === seg.juan) cur.parts.push(part);
    else juans.push({ name: seg.juan, first: start, last, parts: [part] });
  }
  for (let n = 0; n < juans.length - 1; n++) juans[n].last = juans[n + 1].first - 1;
  return juans;
}

/** 页所在的卷 */
export function juanAt(juans: readonly OutlineJuan[], page: number): OutlineJuan | null {
  for (const juan of juans) if (page >= juan.first && page <= juan.last) return juan;
  return null;
}

/** 卷界刻度：每卷头一页在清单里的位置，换了集的是大刻度 */
export function juanTicks(juans: readonly OutlineJuan[], positions: ReadonlyMap<number, number>): Array<{ i: number; major: boolean }> {
  const ticks: Array<{ i: number; major: boolean }> = [];
  for (const [n, juan] of juans.entries()) {
    const i = positions.get(juan.first);
    if (i === undefined) continue;
    ticks.push({ i, major: n === 0 || jiOf(juan.name) !== jiOf(juans[n - 1].name) });
  }
  return ticks;
}

/** 宽缩略图下面标的卷名：从左到右，放下一个才放下一个（字宽按 12px 估），放不下或伸出右缘的只留刻度 */
export function fitLabels(
  juans: readonly OutlineJuan[], positions: ReadonlyMap<number, number>, width: number, count: number,
): Array<{ x: number; text: string }> {
  const labels: Array<{ x: number; text: string }> = [];
  let edge = 0; // 下一个卷名至少要从这里开始
  for (const juan of juans) {
    const i = positions.get(juan.first);
    if (i === undefined) continue;
    const x = xOfPage(i, width, count) + 2;
    const textWidth = juan.name.length * 12;
    if (x < edge || x + textWidth > width) continue;
    labels.push({ x, text: juan.name });
    edge = x + textWidth + 8;
  }
  return labels;
}
