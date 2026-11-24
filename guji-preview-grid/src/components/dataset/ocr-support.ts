// 可疑额外内容提示：转写里有、OCR 里没有的成段文字 → 渲染图字格。
// 依据是两份已缓存的 PaddleOCR 文本（整页 markdown、分列 markdown）；对齐在浏览器内做，
// 编辑缓冲每变一次就重算。不触发识别、不改文字。
// OCR 整段漏识同样会命中，所以只是提示：初校页回放里「整页与分列都没有」的 ≥8 字段
// 约每 20 页出现 1 处，须对照原图后再决定是否删除。
import type { CharHighlight, IRDocument, IRPage } from "@/ir/types";
import type { L3Page } from "@/ir/layout3";
import { activeCellRect } from "./scan-grid";

/** 成段的最少字数（去标点）。初校页上 6–7 字的「OCR 没有」多为生僻字连带的漏识，不成段。 */
export const OCR_EXTRA_MIN = 8;

// ---- OCR 文本归一（与 tools/dataset/kangxi_page_tool.py 的 _norm / _ocr_groups 同口径） ----

// 〔〕 与 【】 同为书名框（站点转录的另一种写法，OCR 也会把黑框读成 〔）
const PUNCT_STRIP = new Set([..."。，·\"：:、；《》【】〔〕*　 \t\n\r"]);
const norm = (text: string) => [...text].filter((ch) => !PUNCT_STRIP.has(ch)).join("");

/** 页缘邊題（「子集上·丂部」一类）物理上是最左一列，OCR 排在末组；其字会与正文伪匹配。 */
const SIDE_STRIP = /康熙字典|[子丑寅卯辰巳午未申酉戌亥]集[上中下]?/;

/** markdown 的空行分组＝物理列；只剔除末尾至多 2 个含卷次题签的短组。 */
export function ocrGroups(markdown: string): string[] {
  const groups = markdown.split("\n\n").map((g) => g.replace(/\n/g, "")).filter((g) => g.trim() !== "");
  let dropped = 0;
  while (groups.length && dropped < 2) {
    const tail = norm(groups[groups.length - 1]);
    if ([...tail].length <= 16 && SIDE_STRIP.test(tail)) {
      groups.pop();
      dropped++;
    } else break;
  }
  return groups;
}

/** 正文不足 20 个归一字视为残缺结果（与服务端 _MIN_OCR_CHARS 一致）。 */
export const MIN_OCR_CHARS = 20;

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null;

const isHan = (ch: string) => {
  const cp = ch.codePointAt(0)!;
  return (cp >= 0x3400 && cp <= 0x9fff) || (cp >= 0xf900 && cp <= 0xfaff)
    || (cp >= 0x20000 && cp <= 0x323af) || (cp >= 0xe000 && cp <= 0xf8ff);
};

/** 两份缓存文件的内容 → 两路归一化文本；不可用的那一路为 null。
 *  整页：去邊題后拼接。分列：是裁剪图识别，会夹带 markdown 表格与拉丁注音，只留汉字与私用区字。
 *  分列缓存须 8 列齐全、每列都有结果，否则整份不用。 */
export function ocrText(whole: unknown, columns: unknown): { whole: string | null; columns: string | null } {
  let wholeText: string | null = null;
  if (isRecord(whole) && typeof whole.markdown === "string" && (whole.model ?? "paddle") === "paddle") {
    const text = norm(ocrGroups(whole.markdown).join(""));
    wholeText = [...text].length >= MIN_OCR_CHARS ? text : null;
  }
  let columnText: string | null = null;
  if (isRecord(columns) && columns.model === "paddle" && Array.isArray(columns.columns)
    && columns.columns.length === 8 && columns.columns.every((c, i) => isRecord(c) && c.index === i + 1
      && typeof c.x1 === "number" && typeof c.x2 === "number" && "markdown" in c && typeof c.markdown === "string")) {
    columnText = columns.columns.map((c) => [...norm(ocrGroups(c.markdown as string).join(""))].filter(isHan).join("")).join("");
  }
  return { whole: wholeText, columns: columnText };
}

// ---- 转写侧字符流 ----

const SKIP = new Set([..."•$¥"]);

/** 一页的阅读序字符流：去标点、空白与占位 *，保留每个字在渲染图里的落点（大字格或小字格）。 */
export interface StreamChar { ch: string; target: CharHighlight }

export function pageStream(page: IRPage): StreamChar[] {
  const out: StreamChar[] = [];
  for (const band of page.bands) for (const line of band.lines) {
    let cp = 0;
    for (const el of line.elements) for (const ch of el.text) {
      if (!SKIP.has(ch) && !PUNCT_STRIP.has(ch) && !/\s/.test(ch)) {
        out.push({ ch, target: el.class === "large" ? { kind: "large", elId: el.id } : { kind: "cell", lineId: line.id, cp } });
      }
      cp++;
    }
  }
  return out;
}

// ---- 序列对齐（CPython difflib.SequenceMatcher(autojunk=False) 的逐行移植） ----

interface Match { a: number; b: number; size: number }

function matchingBlocks(a: readonly string[], b: readonly string[]): Match[] {
  const la = a.length, lb = b.length;
  const b2j = new Map<string, number[]>();
  b.forEach((ch, j) => {
    const list = b2j.get(ch);
    if (list) list.push(j);
    else b2j.set(ch, [j]);
  });
  const longest = (alo: number, ahi: number, blo: number, bhi: number): Match => {
    let besti = alo, bestj = blo, bestsize = 0;
    let j2len = new Map<number, number>();
    for (let i = alo; i < ahi; i++) {
      const next = new Map<number, number>();
      for (const j of b2j.get(a[i]) ?? []) {
        if (j < blo) continue;
        if (j >= bhi) break;
        const k = (j2len.get(j - 1) ?? 0) + 1;
        next.set(j, k);
        if (k > bestsize) {
          besti = i - k + 1;
          bestj = j - k + 1;
          bestsize = k;
        }
      }
      j2len = next;
    }
    while (besti > alo && bestj > blo && a[besti - 1] === b[bestj - 1]) {
      besti--;
      bestj--;
      bestsize++;
    }
    while (besti + bestsize < ahi && bestj + bestsize < bhi && a[besti + bestsize] === b[bestj + bestsize]) bestsize++;
    return { a: besti, b: bestj, size: bestsize };
  };
  const queue: Array<[number, number, number, number]> = [[0, la, 0, lb]];
  const found: Match[] = [];
  while (queue.length) {
    const [alo, ahi, blo, bhi] = queue.pop()!;
    const { a: i, b: j, size: k } = longest(alo, ahi, blo, bhi);
    if (!k) continue;
    found.push({ a: i, b: j, size: k });
    if (alo < i && blo < j) queue.push([alo, i, blo, j]);
    if (i + k < ahi && j + k < bhi) queue.push([i + k, ahi, j + k, bhi]);
  }
  found.sort((x, y) => x.a - y.a || x.b - y.b);
  const merged: Match[] = [];
  let a1 = 0, b1 = 0, k1 = 0;
  for (const { a, b, size } of found) {
    if (a1 + k1 === a && b1 + k1 === b) k1 += size;
    else {
      if (k1) merged.push({ a: a1, b: b1, size: k1 });
      a1 = a;
      b1 = b;
      k1 = size;
    }
  }
  if (k1) merged.push({ a: a1, b: b1, size: k1 });
  return merged;
}

function runsOf(flags: readonly boolean[]): Array<[number, number]> {
  const out: Array<[number, number]> = [];
  let start = -1;
  flags.forEach((flag, i) => {
    if (flag && start < 0) start = i;
    else if (!flag && start >= 0) {
      out.push([start, i]);
      start = -1;
    }
  });
  if (start >= 0) out.push([start, flags.length]);
  return out;
}

/** span 中有多大比例的字能以 ≥minLen 的连续子串在 window 里找到（任意顺序、允许重叠计一次）。 */
function movedCoverage(span: readonly string[], window: readonly string[], minLen = 3): number {
  const n = span.length;
  if (!n) return 0;
  const haystack = window.join("");
  const covered = new Array<boolean>(n).fill(false);
  let i = 0;
  while (i < n) {
    let best = 0;
    for (let j = i + minLen; j <= n && haystack.includes(span.slice(i, j).join("")); j++) best = j - i;
    if (best) {
      covered.fill(true, i, i + best);
      i += best;
    } else i++;
  }
  return covered.filter(Boolean).length / n;
}

export interface OcrSpan {
  start: number;
  end: number;
  text: string;
  /** extra＝OCR 没有、两侧锚点紧邻；order＝只是 OCR 阅读序不同；differ＝同位置 OCR 另有一段；edge＝贴页首/页尾无锚点 */
  kind: "extra" | "order" | "differ" | "edge";
  /** 两侧锚点之间 OCR 另有的字数 */
  bridge: number | null;
  moved: number;
}

/** 转写流中 OCR 不支撑的成段文字及其类别。 */
export function ocrSpans(stream: readonly string[], ocr: readonly string[], minSpan = OCR_EXTRA_MIN): OcrSpan[] {
  const raw: Array<number | null> = stream.map(() => null);
  for (const { a, b, size } of matchingBlocks(stream, ocr)) {
    for (let t = 0; t < size; t++) raw[a + t] = b + t;
  }
  const unsupported = raw.map((q) => q === null);
  // 常见字（又/也/韻…）的偶然对位会把一段多余文字切碎：两侧紧挨着无支撑文字的 ≤2 字匹配岛按偶然处理。
  for (const [s, e] of runsOf(unsupported.map((flag) => !flag))) {
    if (e - s > 2) continue;
    const left = Array.from({ length: Math.min(6, s) }, (_, k) => s - 1 - k).some((i) => unsupported[i]);
    const right = Array.from({ length: 6 }, (_, k) => e + k).some((i) => unsupported[i] === true);
    if (left && right) unsupported.fill(true, s, e);
  }
  const anchor = (from: number, step: 1 | -1) => {
    for (let i = from; i >= 0 && i < raw.length; i += step) if (raw[i] !== null) return i;
    return -1;
  };
  const spans: OcrSpan[] = [];
  for (const [s, e] of runsOf(unsupported)) {
    if (e - s < minSpan) continue;
    const left = anchor(s - 1, -1), right = anchor(e, 1);
    const span = stream.slice(s, e);
    if (left < 0 || right < 0) {
      spans.push({ start: s, end: e, text: span.join(""), kind: "edge", bridge: null, moved: 0 });
      continue;
    }
    const bridge = raw[right]! - raw[left]! - 1;
    const size = e - s;
    const moved = movedCoverage(span, ocr.slice(Math.max(0, raw[left]! - size - 20), raw[right]! + size + 20));
    const kind = moved >= 0.5 ? "order" : bridge <= Math.max(2, 0.3 * size) ? "extra" : "differ";
    spans.push({ start: s, end: e, text: span.join(""), kind, bridge, moved });
  }
  return spans;
}

// ---- 两路判据 → 渲染图字格 ----

export interface OcrExtraSpan {
  /** 字符流下标区间 [start, end) */
  start: number;
  end: number;
  text: string;
  bridge: number;
  /** 2＝整页与分列 OCR 都没有；1＝本页没有可用的分列 OCR，只有整页一路的证据 */
  sources: 1 | 2;
}

/** 分列 OCR 的总字数不足整页的六成时，它「没有」不说明什么，不作旁证。 */
const COLUMN_USABLE = 0.6;

/** 可疑额外内容：整页 OCR 不支撑且两侧锚点紧邻；分列 OCR 里能找到这段字就不算（是整页 OCR 漏识）。 */
export function findOcrExtra(stream: readonly string[], ocr: { whole: string | null; columns: string | null }): OcrExtraSpan[] {
  if (!ocr.whole) return [];
  const columns = ocr.columns && [...ocr.columns].length >= COLUMN_USABLE * [...ocr.whole].length ? [...ocr.columns] : null;
  const out: OcrExtraSpan[] = [];
  for (const span of ocrSpans(stream, [...ocr.whole])) {
    if (span.kind !== "extra") continue;
    const text = [...span.text];
    if (columns && movedCoverage(text, columns) >= 0.5) continue;
    out.push({ start: span.start, end: span.end, text: span.text, bridge: span.bridge!, sources: columns ? 2 : 1 });
  }
  return out;
}

/** 版框小格里的一个色块：同一小列里连续的格并成一块（与 compareBlankCells 同坐标系，左上起算）。
 *  note 是整段候选的说明，同一段拆成的几块共用。 */
export interface OcrExtraMark {
  colStart: number;
  colEnd: number;
  rowStart: number;
  rowEnd: number;
  note: string;
  /** 2＝整页与分列 OCR 都没有；1＝本页没有可用的分列 OCR，只有整页一路的证据 */
  sources: 1 | 2;
}

const spanTitle = (span: OcrExtraSpan) =>
  `OCR 无此段（${[...span.text].length} 字）：${span.text}。${span.sources === 2 ? "整页与分列 OCR 都没有" : "整页 OCR 没有（本页的分列 OCR 不可用）"}，疑似草稿多出；OCR 整段漏识也会这样标，请对照原图确认后手动删除`;

/** 候选段 → 当前版面的字格色块；排在版面之外（已被封顶裁掉）的字不标。 */
export function ocrExtraMarks(doc: IRDocument, page: L3Page, ocr: { whole: string | null; columns: string | null }): OcrExtraMark[] {
  const irPage = doc.pages.find((p) => p.no === page.no);
  if (!irPage) return [];
  const stream = pageStream(irPage);
  const marks: OcrExtraMark[] = [];
  for (const span of findOcrExtra(stream.map((c) => c.ch), ocr)) {
    const note = spanTitle(span);
    // 同一小列段里的各行：格键 → 自上而下的字
    const columns = new Map<string, Map<number, string>>();
    for (let i = span.start; i < span.end; i++) {
      const rect = activeCellRect(page, stream[i].target);
      if (!rect) continue;
      const key = `${rect.colStart}:${rect.colEnd}`;
      const rows = columns.get(key) ?? new Map<number, string>();
      if (!rows.has(rect.rowStart)) rows.set(rect.rowStart, stream[i].ch);
      columns.set(key, rows);
    }
    for (const [key, rows] of columns) {
      const [colStart, colEnd] = key.split(":").map(Number);
      let block: OcrExtraMark | null = null;
      for (const row of [...rows.keys()].sort((x, y) => x - y)) {
        if (block && block.rowEnd === row) block.rowEnd = row + 1;
        else {
          block = { colStart, colEnd, rowStart: row, rowEnd: row + 1, note, sources: span.sources };
          marks.push(block);
        }
      }
    }
  }
  return marks;
}
