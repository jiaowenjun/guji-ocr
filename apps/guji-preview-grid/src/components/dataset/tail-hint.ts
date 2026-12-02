// 页尾待核 → 页尾候选字。页尾裁点没法确认时，kangxi_page_tool.py 在草稿末尾留一行注释：
//   // 页尾待核：OCR 余文「…」N 字，库文邻文「…」，<原因>；请核对末列原图
// 邻文是裁点之后的库文（至多 4 字）。转写比原书页尾短时，渲染图末尾（最左大列的底部）留着原图有墨、
// 渲染为空的格子——空格对照里的红格。这里把邻文的字按阅读序逐个预先画在这些红格上（第 k 格画第 k 字，
// 画到红格或邻文用完、遇到新字头 # 为止）：左键第 k 格一次补上前 k 字，右键删除那一格的提示。
// 初校编辑历史（2026-12）里这类页尾几乎都是补邻文的前 N 字（N＝OCR 余文字数，OCR 只是把生僻字认成了
// 形近字：嶸官高→嵥𡴎高、太→𠀤），多字时原来要逐字点或整段粘贴，现在点最后一格一次补齐。
// 补上去的字排在注释行之前，注释行始终是本页最后一行（它后面本来就有内容的，这时移到页尾）；
// 注释里的邻文同时去掉这几个字（补完写作「（无）」），下一次接着取剩下的。
// 一次改动、一步撤销还原。只改编辑缓冲，写盘交给自动保存。纯函数。
import type { CellHint } from "@/components/matrix/MatrixPages";
import { gjSourceLines } from "@/ir/gj2ir";
import type { L3Page } from "@/ir/layout3";
import { getPageFrame } from "@/ir/page-frame";
import { scanInline } from "@/parser/inline-tokens";
import type { ScanCell } from "./scan-grid";

const NOTE = "页尾待核：";
/** 管线写「（无）」表示裁点之后库文里没有可取的字；邻文补完也写成这样 */
const NONE = "（无）";
const MARKER = /^@(\d+)\s*(?:\/\/.*)?$/;

/** 某处最后一个内容之后的位置；它前面是小字时新字可以直接接在后面 */
interface Anchor { at: number; small: boolean }

/** 一行最后一个内容之后的位置。内容＝文字、圈注和书名号的括号：闭括号跟着它前面的书名，
 *  新字排在闭括号之后（@1103 页尾「【正⏎韻】」，邻文第一字曾排成「韻郞】」）；
 *  行尾没闭合的开括号之后接着排（新字是那个书名的第一字）。行尾的 $、注释不算；页码行没有 */
function lastContent(line: { text: string; from: number }): Anchor | null {
  if (MARKER.test(line.text)) return null;
  const end = scanInline(line.text).tokens.findLast((t) => t.kind !== "break" && t.kind !== "comment");
  // 记号带着它当时的字号：括号沿用前面文字的；圈注和 # 之后是大字，接不上，另起一行
  return end ? { at: line.from + end.to, small: end.size === "small" } : null;
}

/** pos 处换行符的长度：\r\n 是 2，\n 是 1，没有是 0 */
function eol(text: string, pos: number): number {
  return text[pos] === "\r" && text[pos + 1] === "\n" ? 2 : text[pos] === "\n" ? 1 : 0;
}

export interface TailReview {
  /** 库文邻文：裁点之后的库文，至多 4 字 */
  nearby: string;
  /** 注释行在编辑缓冲里的范围 [from, to)（不含换行），以及其中邻文的范围 */
  from: number;
  to: number;
  nearbyFrom: number;
  nearbyTo: number;
  /** 注释行之前本页最后一个内容记号：新字接在它后面（小字直接接，否则另起一行）。本页在注释行之前没有内容时是 null */
  before: Anchor | null;
  /** 注释行之后本页还有非空的行：注释行要移到最后（end 是最后一行的末尾）；
   *  anchor 是这些行里最后一个内容记号（新字接在它后面），后面只有注释行时是 null */
  after: { end: number; anchor: Anchor | null } | null;
}

/** 本页最后一行「页尾待核」注释。只认本页；邻文是「（无）」的没有可取的字 */
export function parseTailReview(text: string, page: number): TailReview | null {
  let inPage = false, review: TailReview | null = null, before: Anchor | null = null;
  for (const line of gjSourceLines(text)) {
    const marker = MARKER.exec(line.text);
    if (marker) {
      if (inPage) break; // 下一页开始
      inPage = Number(marker[1]) === page;
      before = null;
      continue;
    }
    if (!inPage) continue;
    const tokens = scanInline(line.text).tokens;
    if (tokens.length === 1 && tokens[0].kind === "comment" && line.text.includes(NOTE)) {
      // 有多行时以最后一行为准
      const match = /库文邻文「([^」]*)」/.exec(line.text);
      review = null;
      if (match && match[1] && match[1] !== NONE) {
        const nearbyFrom = line.from + match.index + match[0].indexOf("「") + 1;
        review = { nearby: match[1], from: line.from, to: line.from + line.text.length, nearbyFrom, nearbyTo: nearbyFrom + match[1].length, before, after: null };
      }
      continue;
    }
    if (!review) {
      before = lastContent(line) ?? before;
      continue;
    }
    if (line.text.trim()) {
      const after = (review.after ??= { end: 0, anchor: null });
      after.end = line.from + line.text.length;
      const anchor = lastContent(line);
      if (anchor) after.anchor = anchor;
    }
  }
  return review;
}

/** 页尾不匹配的空格：最左大列里排在最后一个字之后的格子中，原图有墨而渲染为空的（阅读序）。
 *  取自空格对照（compareBlankCells 的结果）：排到最后一个字之后的，渲染一侧必是空的，不匹配即原图有墨。 */
export function tailGaps(page: L3Page, compared: readonly { col: number; row: number; match: boolean }[]): ScanCell[] {
  if (!compared.length) return [];
  const { rows, colOffset } = getPageFrame(page);
  const { largeRows } = page.config;
  const band = page.bands.length - 1;
  const left = page.colStarts[band] + colOffset;
  if (left < 0) return []; // 最左大列超出版框，被裁掉了
  // 页尾从最后一个大字之下算起，那里只有一组小字。阅读序：右小列自上而下，再左小列
  const from = Math.max(0, ...page.bands[band].items.filter((item) => item.kind === "large").map((item) => item.r + largeRows));
  const order = (col: number, row: number) => row + (col === left ? rows : 0);
  let last = from - 1;
  for (const item of page.bands[band].items) {
    if (item.kind !== "run" || item.r + item.cells.length <= from) continue;
    // 占位 * 在空格对照里算空格，这里也不算「有字」；半格居中的一列两边都占
    const cols = item.halfShift ? [left, left + 1] : [left + item.c];
    item.cells.forEach((ch, k) => {
      if (ch.trim()) for (const col of cols) last = Math.max(last, order(col, item.r + k));
    });
  }
  return compared
    .filter(({ col, row, match }) => !match && (col === left || col === left + 1) && row >= from && order(col, row) > last)
    .map(({ col, row }) => ({ band, col: col - left, row }))
    .sort((a, b) => order(a.col + left, a.row) - order(b.col + left, b.row));
}

export interface TailHint {
  /** 候选字：画在这一格上的那个字 */
  char: string;
  /** 左键补上的字：邻文的前 k 字（k＝这一格在页尾红格里的序号＋1），最后一个就是 char */
  fill: string;
  nearby: string;
  /** 提示所在的原图片格：band 从右数，col／row 在本大列内从左上数 */
  cell: ScanCell;
  /** 左键采用：把编辑缓冲的 [replaceFrom, replaceTo) 换成 insert（UTF-16 偏移），光标落在 insert 的第 caret 个字符之后 */
  replaceFrom: number;
  replaceTo: number;
  insert: string;
  caret: number;
  title: string;
}

/** 提示在页面上的身份（右键删除时按它记）：补上一字之后其余的红格位置会变 */
export const tailKey = ({ band, col, row }: ScanCell) => `tail:${band}:${col}:${row}`;

export function tailTitle({ cell, nearby, char, fill = char }: Pick<TailHint, "cell" | "nearby" | "char"> & { fill?: string }): string {
  const where = `右起第${cell.band + 1}大列 · ${cell.col ? "右" : "左"}小列 · 第${cell.row + 1}行`;
  const k = [...fill].length;
  const adopt = k > 1 ? `左键把前 ${k} 字「${fill}」一次补到页尾` : "左键补到页尾";
  return `页尾待核：原图此格有墨，转写缺字——库文邻文「${nearby}」的第 ${k} 字「${char}」（${where}）—— ${adopt}，右键删除提示`;
}

/** 左键采用要做的改动：补上 char（可以是几个字），注释行里的邻文换成 rest，注释行保持本页最后一行 */
function tailEdit(text: string, review: TailReview, char: string, rest: string): Omit<TailHint, "char" | "fill" | "nearby" | "cell" | "title"> {
  const note = text.slice(review.from, review.nearbyFrom) + rest + text.slice(review.nearbyTo, review.to); // 去掉这个字之后的注释行
  const start = review.to + eol(text, review.to); // 注释行之后
  const anchor = review.after?.anchor ?? review.before; // 新字接在哪：后面有内容就接在页尾，否则接在注释行之前
  const head = !anchor ? `${char}\n` : anchor.small ? char : `\n${char}`; // 接不上小字就另起一行
  // 注释行后面有内容时整段重排（注释行挪到最后）；新字接在注释行之前的，从那个字之后开始换
  const replaceFrom = anchor && anchor.at < review.from ? anchor.at : review.from;
  const caret = (review.after?.anchor ? review.after.anchor.at - start : 0) + head.length;
  if (!review.after) {
    // 注释行就是页尾：字排在它前面，只动注释里的邻文
    return { replaceFrom, replaceTo: review.nearbyTo, insert: `${head}${text.slice(replaceFrom, review.nearbyFrom)}${rest}`, caret };
  }
  // 注释行后面还有内容：字接在页尾，注释行挪到最后
  const tail = text.slice(start, review.after.end);
  const body = review.after?.anchor
    ? `${tail.slice(0, review.after.anchor.at - start)}${head}${tail.slice(review.after.anchor.at - start)}`
    : `${head}${text.slice(replaceFrom, review.from)}${tail}`; // 后面只有注释行：字还是排在注释行前面
  return { replaceFrom, replaceTo: review.after.end, insert: `${body}\n${note}`, caret };
}

/** 页尾每处红格一个候选字：第 k 格画邻文第 k 字，左键补上前 k 字。页尾有红格、邻文里还有字才有提示；
 *  画到红格用完、邻文用完或遇到新字头（#，补字头要另起一行、带圈注，交给人）为止。
 *  blanks 是当前页的空格对照（原图网格还没回来时没有） */
export function findTailHints(page: L3Page, blanks: readonly { col: number; row: number; match: boolean }[] | undefined, text: string): TailHint[] {
  const review = parseTailReview(text, page.no);
  if (!review || !blanks) return [];
  const gaps = tailGaps(page, blanks);
  const chars = [...review.nearby];
  const stop = chars.indexOf("#");
  const usable = stop < 0 ? chars : chars.slice(0, stop);
  return gaps.slice(0, usable.length).map((cell, k) => {
    const fill = usable.slice(0, k + 1).join("");
    const base = { char: usable[k], fill, nearby: review.nearby, cell, ...tailEdit(text, review, fill, chars.slice(k + 1).join("") || NONE) };
    return { ...base, title: tailTitle(base) };
  });
}

/** 第一处红格上的候选字（只补一字）；没有时为 null */
export function findTailHint(page: L3Page, blanks: readonly { col: number; row: number; match: boolean }[] | undefined, text: string): TailHint | null {
  return findTailHints(page, blanks, text)[0] ?? null;
}

/** 提示的格 → 版框小格（页面左到右、上到下，从 0 起）；画不下的不画 */
export function tailCellHint(page: L3Page, hint: TailHint): CellHint | null {
  const { cols, rows, colOffset } = getPageFrame(page);
  const col = page.colStarts[hint.cell.band] + colOffset + hint.cell.col;
  const row = hint.cell.row;
  if (!(col >= 0 && col < cols && row >= 0 && row < rows)) return null;
  return { key: tailKey(hint.cell), title: hint.title, char: hint.char, colStart: col, colEnd: col + 1, rowStart: row, rowEnd: row + 1 };
}
