// 格式化之后，把排不进版面的页尾截掉。排版引擎（auto-flow）把正文排成一条条大列，版面只有 8 条：排到第 9 条及以后
// 的内容不在这一页上——站点的词条全文比书页长，加页时靠 OCR 的尾裁没做成（OCR 不可用）或没裁够，草稿末尾就带着
// 下页的文字。溢出只按排版引擎算，不看原图：格式化之后的文本再排一遍，从第一条放不下的大列起全部截去。
// 只在「格式化」里做；formatDocument 本身不动，它保证不丢字。纯函数。
import type { BookLayout } from "../../ir/layout-config";
import type { DocChange } from "@/components/editor/edit-ops";
import { gj2ir } from "@/ir/gj2ir";
import { applyBookLayout } from "@/ir/document-layout";

/** 截断在草稿变动历史里的事件名 */
export const TRUNCATE_EVENT = "input.format-truncate";

export interface OverflowCut {
  /** 截断之后的文本 */
  text: string;
  /** 这一步的改动：对格式化之后的文本施行，就得到 text */
  change: DocChange;
  /** 正文排了几条大列、版面有几条 */
  bands: number;
  expected: number;
  /** 截去了多少字（不记空白、字头的 #，也不记留下来的注释行） */
  count: number;
  /** 截去的开头十个字，给通知看 */
  head: string;
}

const isComment = (line: string) => line.trimStart().startsWith("//");

/** 页尾排不进版面时截去溢出的部分；排得下（或版式不限大列数）返回 null。
 *  页尾的注释行（如「页尾待核」）不是正文，留在最后；截断处前面悬空的写法记号（放不下的字头的 #、圈注的 #(、
 *  书名的【）不是内容，一并去掉。截在第 9 大列第一个字之前，前 8 大列的内容原样不动，所以截断之后一定排得进 */
export function truncateOverflow(formatted: string, book?: BookLayout, now = Date.now()): OverflowCut | null {
  if (!book) return null;
  const doc = applyBookLayout(gj2ir(formatted), book);
  const page = doc.pages[0];
  if (!page) return null;
  const expected = (page.layout ?? doc.meta.layout)?.expectedBands;
  if (expected === null || expected === undefined || page.bands.length <= expected) return null;
  const start = page.bands[expected].src?.[0];
  if (start === undefined) return null;
  const tail = formatted.slice(start);
  const comments: string[] = [];
  for (const line of [...tail.split("\n")].reverse()) {
    if (!line.trim()) continue;
    if (!isComment(line)) break;
    comments.unshift(line);
  }
  const kept = formatted.slice(0, start).replace(/\s+$/, "").replace(/(?:#\(?|【|〔|\s)+$/, "");
  const text = kept + (comments.length ? `\n${comments.join("\n")}` : "") + "\n";
  // 截去的字：去掉换行，也不数字头的记号 #（格式化之后的文本行内没有别的空白）
  const removed = tail.split("\n").filter((line) => !comments.includes(line)).join("").replaceAll("#", "");
  const change: DocChange = {
    ops: [{ from: kept.length, to: formatted.length, insert: text.slice(kept.length) }],
    event: TRUNCATE_EVENT, t: now,
  };
  return { text, change, bands: page.bands.length, expected, count: removed.length, head: removed.slice(0, 10) };
}

/** 操作通知里说明这一步 */
export const overflowNote = (cut: OverflowCut): string =>
  `正文排了 ${cut.bands} 大列、版面只有 ${cut.expected} 大列，第 ${cut.expected + 1} 大列起的 ${cut.count} 字已截去（自「${cut.head}」起）`;
