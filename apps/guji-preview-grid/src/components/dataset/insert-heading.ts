// 工具栏「插入标题行」的判定：部题行 #**X部$ 排在页首第一个字头前面，独占一列。
// 草稿由库内字头与释义生成，不带部题行；部的第一个字头就是部首本身，所以 X 取
// 页首第一个字头，并以 214 部首表校验。其余情形不插入（工具栏按钮也不出现），只给出原因。
import rules from "../../semantics/kangxi-rules.json" with { type: "json" };
import { scanInline } from "../../parser/inline-tokens";
import { kangxiEntries, kangxiHeading } from "../../semantics/kangxi";

export type HeadingPlan =
  /** from 是第一个字头行的行首（UTF-16 偏移）；insert 是标题行及其后的空行，前面缺空行时一并补上 */
  | { kind: "insert"; from: number; insert: string; line: string }
  /** 不插入及原因 */
  | { kind: "skip"; reason: string };

/** 部题行：标准形 #**X部$，或后面还带着注的（@398 的 #**人部*⺅同$、部首目录里的 #**刀部*刂同$）。
 *  后者整行不匹配、不算标题，却也列着部首——都不能再插一行 */
const isRadicalTitle = (line: string) => {
  if (kangxiHeading(line)?.kind === "radical") return true;
  if (!line.trimStart().startsWith("#")) return false; // 小字正文里恰好只有「X部」两个字的不算
  const chars = [...scanInline(line).tokens.filter((t) => t.kind === "text").map((t) => t.text).join("").replace(/ /g, "")];
  return chars[1] === "部" && rules.radicals.includes(chars[0]);
};

/** 标题行前面允许有的行：@页码 行、分卷线、空行、注释，以及书名／集名标题 */
const opensPage = (line: string) => {
  const t = line.trim();
  return !t || t.startsWith("//") || /^@\d+$|^=+$/.test(t) || kangxiHeading(line) !== null;
};

export function planHeadingInsertion(gj: string): HeadingPlan {
  const lines = gj.split("\n");
  const title = lines.find(isRadicalTitle);
  if (title !== undefined) return { kind: "skip", reason: `已有标题行 ${title.trim()}` };
  const first = kangxiEntries(gj)[0];
  if (!first) return { kind: "skip", reason: "本页没有字头，没有可排标题行的位置" };
  // 标题行排在页首：第一个字头前面只能有 @页码 行等结构行。页首若是上一页词条的续文，
  // 或字头排在某行的小字后面，本页都不是部的起始页
  if (!lines.slice(0, first.line).every(opensPage) || lines[first.line].slice(0, first.start).trim()) {
    return { kind: "skip", reason: "页首是上一页词条的续文，本页不是部的起始页" };
  }
  const radical = first.chars[0];
  if (!rules.radicals.includes(radical)) {
    return { kind: "skip", reason: `页首第一个字头「${radical}」不是部首，本页不是部的起始页` };
  }
  const from = lines.slice(0, first.line).reduce((at, line) => at + line.length + 1, 0);
  // 标题行排在 @页码 行之后：没有它，写盘时首行就不是 @页码
  if (from === 0) return { kind: "skip", reason: "缺 @页码 行，标题行须排在它之后" };
  const line = `#**${radical}部$`;
  // 前一行不是空行时补一个：标题行独占一列，不与上一行并作同一大列
  const gap = gj.slice(0, from).endsWith("\n\n") ? "" : "\n";
  return { kind: "insert", from, insert: `${gap}${line}\n\n`, line };
}
