// 工具栏「注释」：把一段文本改成注释。注释符与校对页里手敲的写法一致：//：。行内第一个 // 起到行尾
// 都是注释，不印出、不占格（词法见 inline-tokens.ts），格式化也原样留着——所以这里只决定往哪里插注释符。
// 没有选区：在光标处插一个，光标到行尾成了注释。
// 有选区：从选区起点注到首行行尾；选区里后面每一行行首都加注释符，整行成注释。
// 纯函数；位置是 UTF-16 偏移，与编辑器一致。
export const COMMENT_MARK = "//：";

export type CommentPlan =
  /** inserts 是注释符插进去的偏移（从小到大）；caret 是做完后光标的位置：原选区的末尾——没有选区就是
   *  原光标处，在注释符之前。两者都按改后的文本算 */
  | { kind: "insert"; inserts: readonly number[]; caret: number }
  /** 不插及原因 */
  | { kind: "skip"; reason: string };

/** 各行的起点，下标是行号（从 0 起） */
const lineStarts = (text: string) => {
  const starts = [0];
  for (let i = text.indexOf("\n"); i >= 0; i = text.indexOf("\n", i + 1)) starts.push(i + 1);
  return starts;
};

/** 偏移所在的行：起点不大于它的最后一行 */
const lineOf = (starts: readonly number[], at: number) => {
  let lo = 0, hi = starts.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (starts[mid] <= at) lo = mid;
    else hi = mid - 1;
  }
  return lo;
};

/** 已经是注释行：第一个非空白字符就是 //（Python 侧读 .gj 也这么认） */
const isCommentLine = (line: string) => line.trimStart().startsWith("//");

export function planComment(text: string, from: number, to: number): CommentPlan {
  const limit = text.length;
  // 选区两头不分先后
  const start = Math.max(0, Math.min(from, to, limit));
  const end = Math.max(0, Math.min(Math.max(from, to), limit));
  const starts = lineStarts(text);
  const lines = text.split("\n");
  const first = lineOf(starts, start);
  let last = lineOf(starts, end);
  // 选区末尾落在某一行行首：这一行一个字也没选中，不算
  if (last > first && end === starts[last]) last -= 1;
  const inserts: number[] = [];
  // 首行：从选区起点注到行尾。起点之前已经有 // 的，从这里到行尾本来就是注释
  const head = !lines[first].slice(0, start - starts[first]).includes("//");
  if (head) inserts.push(start);
  // 后面每一行：行首加注释符。空行没有可注释的字，已是注释行的不重复加
  for (let li = first + 1; li <= last; li++) {
    if (lines[li].trim() && !isCommentLine(lines[li])) inserts.push(starts[li]);
  }
  if (!inserts.length) {
    return { kind: "skip", reason: start === end ? "光标到行尾已经是注释" : "选区里的字已经是注释" };
  }
  // 没有选区：光标留在原处，在注释符之前。有选区：光标落到原选区的末尾——注释符全都插在它前面
  // （首行那个在选区起点之前，也一样把它往后推），所以按改后的文本要加上它们的长度
  return { kind: "insert", inserts, caret: start === end ? start : end + COMMENT_MARK.length * inserts.length };
}
