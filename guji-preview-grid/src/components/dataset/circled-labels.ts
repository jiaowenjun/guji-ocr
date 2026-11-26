// 原图圈注 → 转写里对应的圈注。圈注不是文字：草稿里没有它们，字头因缺圈而上移，大列也因缺格而不是原图那一条，
// 按位置逐格比对对不上（missing-stars 的逐带配锚同样配不上）。这里把两侧各自按阅读序排成单元序列——
// 小字格、大字槽、圈注槽、居中标签——做一次整页的序列对齐：原图有圈而转写没有的，是待补的圈注；
// 圈在转写里落在哪里，由对齐得出，#(标签) 就补在它后面第一个字头的字头簇里。纯函数。
import type { IRDocument, IRLine } from "@/ir/types";
import type { L3LargeItem, L3Page } from "@/ir/layout3";
import { scanInline, type InlineToken } from "../../parser/inline-tokens";
import type { ScanGrid, ScanRing } from "./scan-grid";

export interface RingHint {
  ring: ScanRing;
  /** 叠放圈里自上而下的序号 */
  stack: number;
  /** 转写里已有对应的圈注 */
  done: boolean;
  /** 未录时 #(标签) 的插入位置（UTF-16 偏移）；null = 转写里找不到对应的字头 */
  insertAt: number | null;
  /** 插入的文本；标签读不出时是 #()，插入后光标停在 caret（括号里） */
  insert: string;
  caret?: number;
  /** 对应的字头在所有最优对齐里都是同一个。false 时补在候选里最靠前的位置，补后要核对 */
  certain: boolean;
  /** 圈在页尾、字头在下一页：圈注独占一行接在页尾 */
  pageEnd?: boolean;
  /** 空的 #() 已经补在那里（标签读不出，等读者填）：再点只是把光标放回括号里，不重复补 */
  open?: boolean;
  /** 这个圈所标的字头：圈下方第一个转写大字的第一个字。页尾圈的字头在下一页；找不到字头时也是 null */
  head: string | null;
  /** 已录入的圈注标签（转写里实际填的，可与原图读出的不同）；未录为 null */
  typed: string | null;
  /** 对齐拿不准落点时（certain 为 false），圈可能标的所有字头，按阅读序；拿得准时没有 */
  candidates?: string[];
  /** 落点是在候选字头里按余画选定的：数字圈，候选里余画等于标签的恰有一个 */
  picked?: "strokes";
  /** 字头的余画还没查到，落点又拿不准：先不给数字标签，补上去的是空的 #() */
  withheld?: true;
}

/** 对齐代价。小字格沿用 missing-stars 的取值。大字槽、圈注槽、居中标签是两侧都有的结构：
 *  - 原图的圈没有对应的已录圈注（RING）是一处待补。
 *  - 原图大字槽在转写里没有对应（SLOT_SKIP）便宜：槽位有杂检。转写大字对不上原图的槽、已录圈注对到
 *    没有圈的槽（LANDMARK）则贵过十个小字格：不然字头前后差几个格时，算法宁可把圈、槽、已录圈注和
 *    字头一并丢掉，也不吸收那几个格的差异，圈就落到了别的字头上；原图里多出一列转写没有的文字时
 *    （纸背透印），甚至整组错位去迁就它。
 *  - 已录圈注与原图圈的标签不同（LABEL_OFF）仍按位置对应：识别或录入有误，位置不会因此变。
 *  - 已录圈注对到读不出的圈（UNREAD）比读出且相同的贵一点、比跳过这个圈便宜：一叠圈里只有一个圈读不出时，
 *    填进去的标签归读出且相同的那一个，不会记到读不出的圈上。 */
const HINT = 3, DROP = 3, DROP_STAR = 4, MISS_INK = 5, EXTRA_ON_BLANK = 7;
const RING = 2, UNREAD = 1, LABEL_OFF = 8, SLOT_SKIP = 2, LANDMARK = 30, CENTERED = 2, NEVER = 1e6;
/** 按语的圆圈笔画很细，原图可能判空也可能判有墨，两种状态都算匹配 */
const THIN = new Set(["〇", "○", "◎"]);
/** 空的 #() 在转写里是两个普通大字 ( 和 )：一个还没填的圈注 */
const HOLE = /^[()]+$/;

/** 原图侧的单元：小字格、圈注槽、大字槽（占两行；相接的槽拆开，末尾可以是单行）、居中标签（一行一个） */
export type ScanTok =
  | { kind: "cell"; blank: boolean }
  | { kind: "ring"; ring: ScanRing }
  | { kind: "large"; rows: number }
  | { kind: "centered" };
/** 转写侧的单元：小字格、大字（circled = 带圈注）、居中标签（一行一个） */
export type TextTok =
  | { kind: "cell"; star: boolean; thin: boolean }
  | { kind: "large"; item: L3LargeItem; circled: boolean }
  | { kind: "centered" };
interface Barrier { start: number; end: number; kind: "ring" | "large" | "centered"; ring?: ScanRing; item?: L3LargeItem }

const ringText = (label: string | null) => (label ? `#(${label})` : "#()");

const DIGITS = "零一二三四五六七八九";
/** 圈注标签是不是数字（汉字数，一…九十九） */
export const isNumeral = (label: unknown): label is string =>
  typeof label === "string" && /^[一二三四五六七八九十]+$/.test(label);

/** 汉字数 → 数；不是数字为 null */
export function numeral(label: string): number | null {
  if (!isNumeral(label)) return null;
  if (!label.includes("十")) return label.length === 1 ? DIGITS.indexOf(label) : null;
  const parts = label.split("十");
  if (parts.length !== 2 || parts[0].length > 1 || parts[1].length > 1) return null;
  return (parts[0] ? DIGITS.indexOf(parts[0]) : 1) * 10 + (parts[1] ? DIGITS.indexOf(parts[1]) : 0);
}

/** 数 → 圈注里的写法：2 二、10 十、15 十五、20 二十、24 二十四 */
export function strokesLabel(extra: number): string {
  const tens = Math.floor(extra / 10), ones = extra % 10;
  return extra < 10 ? DIGITS[extra] : (tens > 1 ? DIGITS[tens] : "") + "十" + (ones ? DIGITS[ones] : "");
}

/** 字头的余画（爬取库 crawl-strokes 的形状）；没收录的字是 null */
export type HeadStrokes = Readonly<Record<string, { extra_strokes: number } | null>>;

/** 原图某大列的单元序列：两小列的小字格按阅读序（右小列自上而下，再左小列），中间夹着占满两小列的槽 */
export function scanBand(scan: ScanGrid, band: number, rowCap: number): ScanTok[] {
  const out: ScanTok[] = [];
  if (!scan.bands[band]) return out;
  const blank = new Set(scan.blank_cells.filter((cell) => cell.band === band).map(({ col, row }) => `${col}:${row}`));
  const taken = new Set<number>();
  const barriers: Barrier[] = [];
  const add = (rows: number[], kind: Barrier["kind"]) => {
    for (const row of [...new Set(rows)].sort((a, b) => a - b)) {
      if (taken.has(row)) continue;
      taken.add(row);
      const last = barriers.at(-1);
      if (last && last.kind === kind && last.end === row) last.end = row + 1;
      else barriers.push({ start: row, end: row + 1, kind });
    }
  };
  // 每个圈自成一个槽：叠放的圈行行相邻，不能并进同一个锚点
  for (const ring of scan.rings ?? []) {
    if (ring.band !== band) continue;
    const top = Math.round(ring.row) - 1;
    barriers.push({ start: top, end: top + 2, kind: "ring", ring });
    taken.add(top); taken.add(top + 1);
  }
  add(scan.large_rows?.[band] ?? [], "large");
  add(scan.centered_rows?.[band] ?? [], "centered");
  barriers.sort((a, b) => a.start - b.start);
  // 大列底部两小列几乎全空的区块是未排字区，不参与对齐（偶有一两个墨点不算排了字）
  let unusedFrom = rowCap;
  for (let row = rowCap - 2; row >= 0; row--) {
    let empty = 0;
    for (let r = row; r < rowCap; r++) for (const col of [1, 0]) if (blank.has(`${col}:${r}`)) empty++;
    if (empty < (rowCap - row) * 2 * .85) break;
    unusedFrom = row;
  }
  const cells = (from: number, to: number) => {
    for (const col of [1, 0]) for (let row = from; row < to; row++)
      if (row < unusedFrom) out.push({ kind: "cell", blank: blank.has(`${col}:${row}`) });
  };
  // 没有一个槽位、排过字的行里墨迹还零星分散的大列不是正文：纸背透印、污点。正文小列是连续排字的。
  if (!barriers.length && unusedFrom > 0) {
    const scattered = [...blank].filter((key) => Number(key.split(":")[1]) < unusedFrom).length;
    if (scattered / (unusedFrom * 2) > .3) return out;
  }
  let cursor = 0;
  for (const barrier of barriers) {
    if (barrier.start > cursor) cells(cursor, Math.min(barrier.start, rowCap));
    cursor = Math.min(barrier.end, rowCap);
    if (barrier.kind === "ring") out.push({ kind: "ring", ring: barrier.ring! });
    // 相邻的大字槽连成一片（字头下紧跟古文变体、多字标题）时按两行一个槽拆开，才对得上一个一个的转写大字
    else if (barrier.kind === "large")
      for (let row = barrier.start; row < barrier.end; row += 2) out.push({ kind: "large", rows: Math.min(2, barrier.end - row) });
    else for (let row = barrier.start; row < barrier.end; row++) out.push({ kind: "centered" });
  }
  if (cursor < rowCap) cells(cursor, rowCap);
  return out;
}

/** 转写某大列的单元序列，排法同原图侧；大列之间不留标记，草稿的大列界本就不必与原图重合。
 *  空的 #() 不产出单元：它是一个还没填的圈注，那个圈仍在待补之列，填上标签才算。 */
export function textBand(page: L3Page, circled: Set<string>, band: number): TextTok[] {
  const out: TextTok[] = [];
  const { largeRows } = page.config;
  const barriers: Barrier[] = [];
  const cells: Array<{ row: number; col: number; star: boolean; thin: boolean }> = [];
  for (const item of page.bands[band]?.items ?? []) {
    if (item.kind === "large") { if (!HOLE.test(item.text)) barriers.push({ start: item.r, end: item.r + largeRows, kind: "large", item }); }
    else if (item.halfShift) barriers.push({ start: item.r, end: item.r + item.cells.length, kind: "centered" });
    else item.cells.forEach((ch, k) => cells.push({ row: item.r + k, col: item.c, star: ch !== "" && !ch.trim(), thin: THIN.has(ch) }));
  }
  barriers.sort((a, b) => a.start - b.start);
  const emit = (from: number, to: number) => {
    const inside = cells.filter((cell) => cell.row >= from && cell.row < to).sort((a, b) => b.col - a.col || a.row - b.row);
    for (const cell of inside) out.push({ kind: "cell", star: cell.star, thin: cell.thin });
  };
  let cursor = 0;
  for (const barrier of barriers) {
    if (barrier.start > cursor) emit(cursor, barrier.start);
    if (barrier.kind === "large") out.push({ kind: "large", item: barrier.item!, circled: circled.has(barrier.item!.elId) });
    else for (let row = barrier.start; row < barrier.end; row++) out.push({ kind: "centered" });
    cursor = Math.max(cursor, barrier.end);
  }
  emit(cursor, Infinity);
  return out;
}

/** 整页阅读序对齐。f[i][j] = text[0..i) 对 scan[0..j) 的最小代价，g = 从 (i, j) 到段尾的最小代价。 */
export function alignRings(T: TextTok[], S: ScanTok[]) {
  const n = T.length, m = S.length, W = m + 1;
  const skipS = (j: number): number => {
    const s = S[j];
    return s.kind === "cell" ? (s.blank ? HINT : DROP) : s.kind === "ring" ? RING : s.kind === "large" ? SLOT_SKIP : CENTERED;
  };
  const skipT = (i: number): number => {
    const t = T[i];
    return t.kind === "cell" ? (t.star ? DROP_STAR : DROP) : t.kind === "large" ? LANDMARK : CENTERED;
  };
  const pair = (i: number, j: number): number => {
    const t = T[i], s = S[j];
    if (t.kind === "cell" && s.kind === "cell")
      return t.thin ? 0 : t.star ? (s.blank ? 0 : MISS_INK) : s.blank ? EXTRA_ON_BLANK : 0;
    if (t.kind === "large" && s.kind === "ring")
      return t.circled ? (s.ring.label === null ? UNREAD : s.ring.label !== t.item.text ? LABEL_OFF : 0) : NEVER;
    if (t.kind === "large" && s.kind === "large") return (t.circled ? LANDMARK : 0) + 2 - s.rows;
    if (t.kind === "centered" && s.kind === "centered") return 0;
    // 转写里的居中标签可以是普通小字（草稿的「古文：」），原图的居中标签也可以没被认出来
    if (t.kind === "centered" && s.kind === "cell") return s.blank ? EXTRA_ON_BLANK : 0;
    if (t.kind === "cell" && s.kind === "centered") return t.star ? MISS_INK : 0;
    return NEVER;
  };
  const f = new Int32Array((n + 1) * W), g = new Int32Array((n + 1) * W);
  for (let j = 1; j <= m; j++) f[j] = f[j - 1] + skipS(j - 1);
  for (let i = 1; i <= n; i++) {
    f[i * W] = f[(i - 1) * W] + skipT(i - 1);
    for (let j = 1; j <= m; j++)
      f[i * W + j] = Math.min(f[(i - 1) * W + j - 1] + pair(i - 1, j - 1), f[i * W + j - 1] + skipS(j - 1), f[(i - 1) * W + j] + skipT(i - 1));
  }
  for (let j = m - 1; j >= 0; j--) g[n * W + j] = skipS(j) + g[n * W + j + 1];
  for (let i = n - 1; i >= 0; i--) {
    g[i * W + m] = skipT(i) + g[(i + 1) * W + m];
    for (let j = m - 1; j >= 0; j--)
      g[i * W + j] = Math.min(pair(i, j) + g[(i + 1) * W + j + 1], skipS(j) + g[i * W + j + 1], skipT(i) + g[(i + 1) * W + j]);
  }
  // 回溯一条最优对齐：matchS[j] = 原图单元 j 对上的转写单元（-1 = 跳过）。等代价时先跳过原图单元、再配对：
  // 一叠圈都读不出时，填进去的标签归最上面那一个（它是数字，下面的是增）。
  const matchS = new Int32Array(m).fill(-1);
  let i = n, j = m;
  while (i > 0 || j > 0) {
    if (j > 0 && f[i * W + j] === f[i * W + j - 1] + skipS(j - 1)) j--;
    else if (i > 0 && j > 0 && f[i * W + j] === f[(i - 1) * W + j - 1] + pair(i - 1, j - 1)) { matchS[j - 1] = i - 1; i--; j--; }
    else i--;
  }
  return { f, g, W, n, m, opt: f[n * W + m], skipS, matchS };
}

/** 空 #() 拆成的半个大字： ( 或 ) */
const holeHalf = (token: InlineToken, half: string) => token.kind === "text" && token.size === "large" && token.text === half;

/** 一行里某个字之前的圈注在整份文本里的起止。 #(标签) 与字头同行；空的 #() 是还没填的圈注，同样算一个。 */
function circlesBefore(line: string, lineStart: number, before: number): Array<{ from: number; to: number }> {
  const own: Array<{ from: number; to: number }> = [];
  const start = (token: InlineToken) => lineStart + token.from - (line[token.from - 1] === "#" ? 1 : 0);
  let hole = -1;
  for (const token of scanInline(line).tokens) {
    if (token.from >= before) break;
    if (token.kind === "circle") own.push({ from: start(token), to: lineStart + token.to });
    else if (holeHalf(token, "(")) hole = start(token);
    else if (holeHalf(token, ")") && hole >= 0) { own.push({ from: hole, to: lineStart + token.to }); hole = -1; }
    else if (token.kind === "text" && token.size === "large") { own.length = 0; hole = -1; } // 同行前面另有一个大字：那些圈是它的
  }
  return own;
}

/** 字头簇里插 #(标签) 的位置。圈注自上而下叠放：第 stack 个圈插在已有的第 stack 个圈注之前，
 *  已有的不够多就紧挨在字头前（同行的圈注之后；旧写法圈注独占一行、叠在字头行上方）。 */
function clusterAt(text: string, lines: Map<string, IRLine>, item: L3LargeItem, stack: number): number | null {
  const char = lines.get(item.lineId)?.cpSrcs?.[item.cpStart];
  if (char === undefined) return null;
  const lineStart = text.lastIndexOf("\n", char - 1) + 1;
  const lineEnd = text.indexOf("\n", char);
  const line = text.slice(lineStart, lineEnd < 0 ? undefined : lineEnd);
  const head = char - (line[char - lineStart - 1] === "#" ? 1 : 0);
  const own = circlesBefore(line, lineStart, char - lineStart);
  const circles = own.map((circle) => circle.from);
  const circleLike = (token: InlineToken) => token.kind === "circle" || holeHalf(token, "(") || holeHalf(token, ")");
  for (let end = lineStart - 1; end > 0;) {
    const start = text.lastIndexOf("\n", end - 1) + 1;
    const above = text.slice(start, end);
    const tokens = scanInline(above).tokens;
    // 上一行只有圈注（或是空的 #()）才是叠在字头上方的圈注
    if (!tokens.some(circleLike) || tokens.some((token) => token.kind !== "size" && !circleLike(token))) break;
    circles.unshift(...circlesBefore(above, start, Infinity).map((circle) => circle.from));
    end = start - 1;
  }
  if (stack < circles.length) return circles[stack];
  const last = own.at(-1);
  return last ? last.to : head;
}

/** 页尾已有的圈注行（只有 #(…) 的行，空的 #() 也算），自上而下 */
function tailCircles(text: string): Array<{ line: string; from: number }> {
  const out: Array<{ line: string; from: number }> = [];
  let from = text.length;
  for (const line of [...text.split("\n")].reverse()) {
    from -= line.length;
    if (line === "") { from -= 1; continue; }   // 末尾的空行
    if (!/^#\([^()]*\)$/.test(line)) break;
    out.unshift({ line, from });
    from -= 1;
  }
  return out;
}

export function ringTitle(hint: RingHint): string {
  const { band, row } = hint.ring;
  const ring = hint.ring;
  const where = `右起第${band + 1}大列 · 第${Math.round(row)}行上方`;
  // 已录的圈以转写里的标签为准（原图读不出时也说得清录了什么）
  const label = hint.done ? hint.typed ?? ring.label ?? "?" : ring.label ?? "?";
  // 标签读不出时它的来路：与字头余画对不上，还是按余画推定的
  const why = ring.conflict
    ? `模板读作「${ring.conflict.label}」，其下字头「${hint.head ?? "?"}」的余画是 ${ring.conflict.extra}，两者不一致`
    : ring.by === "strokes" ? `标签读不出，按字头「${hint.head ?? "?"}」的余画推定`
    : ring.by === "stack" ? "标签读不出，按叠放次序推定（叠在数字下面的圈是增）" : "";
  if (hint.done) return `原图圈注「${label}」已录入转写（${where}）`;
  if (hint.insertAt === null) return `原图圈注「${label}」（${where}）—— 转写里找不到对应的字头，请对照原图手工补`;
  if (hint.open)
    return `原图圈注（${where}）—— 已补上空的 #()，请在括号里填入标签${why ? `（${why}）` : ring.label ? `（原图读作「${ring.label}」）` : ""}；左键把光标放回括号里，右键删除提示`;
  if (hint.pageEnd) return `原图圈注「${label}」（${where}）—— ${why ? `${why}；` : ""}圈在页尾，字头在下一页，左键把 ${hint.insert.trim()} 接在页尾，右键删除提示`;
  if (ring.conflict) return `原图圈注（${where}）—— ${why}；左键补上空的 #()，请对照原图填写，右键删除提示`;
  if (hint.withheld)
    return `原图圈注「${label}」（${where}）—— 对应的字头不能确定，字头的余画还没查到，先不给数字；左键补上空的 #()，请对照原图填写，右键删除提示`;
  const landing = hint.picked
    ? `落点在几个字头之间不能确定，按字头「${hint.head ?? "?"}」的余画选定；`
    : hint.certain ? "" : "；对应的字头不能确定，补在候选位置里最靠前的一处，补后核对";
  return `原图圈注「${label}」（${where}）—— ${why ? `${why}；` : ""}${landing}转写未录，左键在字头前补 ${hint.insert}，右键删除提示${landing}`;
}

/** ``strokes``（字头余画）给到时，落点拿不准的数字圈按余画在候选字头里选。 */
export function resolveRings(doc: IRDocument, page: L3Page, scan: ScanGrid, text: string, strokes?: HeadStrokes): RingHint[] {
  const rings = scan.rings ?? [];
  if (!rings.length) return [];
  const { config } = page;
  if (config.expectedBands !== 8 || config.smallColumnsPerBand !== 2 || config.largeCols !== 2 || config.largeRows !== 2)
    return rings.map((ring) => ({ ring, stack: 0, done: false, insertAt: null, insert: ringText(ring.label), certain: false, head: null, typed: null }));
  const lines = new Map<string, IRLine>();
  for (const band of doc.pages.find((p) => p.no === page.no)?.bands ?? []) for (const line of band.lines) lines.set(line.id, line);
  const circled = new Set(doc.overlays.filter((overlay) => overlay.kind === "circle").map((overlay) => overlay.target));
  const S: ScanTok[] = [], T: TextTok[] = [];
  for (let band = 0; band < config.expectedBands; band++) S.push(...scanBand(scan, band, config.rowCap));
  for (let band = 0; band < page.bands.length; band++) T.push(...textBand(page, circled, band));
  const { f, g, W, n, opt, skipS, matchS } = alignRings(T, S);
  const firstLarge = (from: number) => { for (let i = Math.max(from, 0); i < T.length; i++) if (T[i].kind === "large") return i; return -1; };
  // 圈所标的字头：圈下方第一个不带圈注的转写大字
  const headAfter = (from: number): string | null => {
    for (let i = Math.max(from, 0); i < T.length; i++) {
      const t = T[i];
      if (t.kind !== "large" || t.circled) continue;
      const [first] = Array.from(t.item.text);
      return first ?? null;
    }
    return null;
  };
  const hints: RingHint[] = [];
  let stack = 0;
  for (const [j, s] of S.entries()) {
    if (s.kind !== "ring") continue;
    const above = S[j - 1];
    // 相邻的两个圈是一叠，哪怕一个在上一大列末尾、一个在下一大列开头（字头在下一大列顶部）
    stack = above?.kind === "ring" ? stack + 1 : 0;
    const base = { ring: s.ring, stack, insert: ringText(s.ring.label) };
    if (matchS[j] >= 0) {
      const matched = T[matchS[j]];
      hints.push({ ...base, done: true, insertAt: null, certain: true, head: headAfter(matchS[j] + 1), typed: matched.kind === "large" ? matched.item.text : null });
      continue;
    }
    // 圈在转写里的位置：所有最优对齐里跳过它的时候，转写已经用到哪里。代价打平时「跳过圈」和「丢一个转写大字」
    // 先后可以互换，单看一条路径会落到字头之后，所以要取整个区间。圈的正下方就是字头：区间起点之后的第一
    // 个转写大字；区间两端各是不同的大字时，落点不能确定。
    let lo = -1, hi = -1;
    for (let i = 0; i <= n; i++) if (f[i * W + j] + skipS(j) + g[i * W + j + 1] === opt) { if (lo < 0) lo = i; hi = i; }
    // 圈在所有文本之后（文本非空）：页尾的圈，字头在下一页，圈注独占一行接在页尾
    if (n > 0 && lo >= n) {
      const insert = (stack > 0 || text.endsWith("\n") ? "" : "\n") + base.insert + "\n";
      const hole = tailCircles(text)[stack]?.line === "#()" ? tailCircles(text)[stack] : undefined;
      hints.push({ ...base, done: false, insert, insertAt: hole?.from ?? text.length, caret: hole ? hole.from + 2 : text.length + insert.indexOf(")"),
        certain: true, pageEnd: true, open: hole !== undefined, head: null, typed: null });
      continue;
    }
    let target = firstLarge(lo);
    // 区间两端各是不同的大字：落点拿不准，区间里的字头都是候选。数字圈按余画选——圈内数字就是所标字头的
    // 余画数，候选里余画等于标签的恰有一个就取它（原图漏认字头槽时，圈会在相邻的几个字头之间摇摆）。
    const candidates: string[] = [];
    if (target >= 0 && firstLarge(hi) !== target)
      for (let i = Math.max(lo, 0); i <= Math.min(hi, T.length - 1); i++) {
        const t = T[i];
        if (t.kind !== "large" || t.circled) continue;
        const [head] = Array.from(t.item.text);
        if (head && !candidates.includes(head)) candidates.push(head);
      }
    let picked: "strokes" | undefined;
    if (candidates.length && strokes && isNumeral(s.ring.label)) {
      const want = numeral(s.ring.label), fits = candidates.filter((head) => strokes[head]?.extra_strokes === want);
      if (fits.length === 1)
        for (let i = Math.max(lo, 0); i <= Math.min(hi, T.length - 1); i++) {
          const t = T[i];
          if (t.kind !== "large" || t.circled) continue;
          if (Array.from(t.item.text)[0] === fits[0]) { target = i; picked = "strokes"; break; }
        }
    }
    const chosen = target >= 0 ? T[target] : undefined;
    const item = chosen?.kind === "large" ? chosen.item : null;
    const insertAt = item ? clusterAt(text, lines, item, stack) : null;
    // 这个圈空的 #() 已经补在那里：等读者填，不再补。格式化会把同行重复的 # 并掉（#()#()#甲 → #()()甲），
    // 第二个起的空圈前面没有 #，也认
    const open = insertAt !== null && (text.startsWith("#()", insertAt) || text.startsWith("()", insertAt));
    // 光标放进括号里：已补的空 #() 是第 2 个字符之后，否则按要插入的 #() 算
    hints.push({ ...base, done: false, insertAt, open, caret: insertAt === null ? undefined : insertAt + (open ? 2 : base.insert.indexOf(")")),
      certain: !open && item !== null && (picked !== undefined || firstLarge(hi) === target), head: item ? headAfter(target) : null, typed: null,
      ...(candidates.length ? { candidates } : {}), ...(picked ? { picked } : {}) });
  }
  return hints;
}
