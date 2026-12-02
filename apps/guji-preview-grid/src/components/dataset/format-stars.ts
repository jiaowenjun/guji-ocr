// 行内归一：* 后面紧挨着不占格标点（。，；·、：等，见 GUJI_PROFILE.stripPunct）时，把 * 挪到标点之后、
// 下一个字格之前；下一个字格前紧挨着开书名号时落在开书名号前，开书名号后紧跟的 * 也挪到开书名号前。
// 《》在词法里是不占格的引号，这里按书名号对待（《*正字通》→ *《正字通》，* 不挪到《之后）。
// 只在一行之内、只与紧挨着的标点串换位：行尾的 *（均式折行排在列底的空格）和行首的 * 不动，大字的 * 不动，
// 也不跨 #、$、注释与页界。
// * 本来就是字格、标点不占格，换位只改写法，版式不变。注释区不动。
import { scanInline, type InlineToken } from "@/parser/inline-tokens";
import { compileProfile } from "@/ir/profile";
import { GUJI_PROFILE } from "@/ir/types";

const cleanText = compileProfile(GUJI_PROFILE);
const OPEN = "【〔《", CLOSE = "】〕》";

export function formatStars(text: string): { text: string; count: number } {
  let count = 0;
  const out = text
    .split(/\r?\n/)
    .map((line) => {
      const ci = line.indexOf("//");
      const head = ci >= 0 ? line.slice(0, ci) : line;
      const tail = ci >= 0 ? line.slice(ci) : "";
      const tokens = scanInline(head).tokens;
      const raw = (t: InlineToken) => head.slice(t.from, t.to);
      const cells = (t?: InlineToken) => (t?.kind === "text" ? cleanText(t.text).cells.length : 0);
      const isStar = (t?: InlineToken): t is InlineToken => t?.kind === "text" && raw(t) === "*";
      const isPunct = (t?: InlineToken): t is InlineToken =>
        t?.kind === "text" && cells(t) === 0 && !isStar(t) && !OPEN.includes(raw(t)) && !CLOSE.includes(raw(t));
      const isOpen = (t?: InlineToken): t is InlineToken =>
        t?.kind === "book-open" || (t?.kind === "text" && raw(t) === "《");
      // 一处换位：unit 里各个 * 的区间删掉，stars 个 * 插到 at
      const edits: Array<{ removes: InlineToken[]; stars: number; at: number }> = [];
      let i = 0;
      while (i < tokens.length) {
        if (!isStar(tokens[i])) { i++; continue; }
        const first = i;
        // 连排的 *；其后夹着标点的 * 也并进来（*。*。 整体挪）
        while (isStar(tokens[i + 1]) && tokens[i + 1].from === tokens[i].to) i++;
        let end = i, punct = 0;
        for (let k = i + 1; k < tokens.length && tokens[k].from === tokens[end].to; k++) {
          if (isPunct(tokens[k]) || isStar(tokens[k])) { if (isPunct(tokens[k])) punct++; end = k; } else break;
        }
        const unit = tokens.slice(first, end + 1).filter(isStar);
        // 行首的 * 不动：换位后行首的逗号会被 attachLeadingCommas 回贴到上一行字头后，格式化两遍结果就不一样了；
        // 大字的 * 是标题居中的空位，不在此例
        if (punct && tokens[first].from > 0 && tokens[first].size === "small") {
          // 挪到标点串之后：下一个字格前紧挨着开书名号时，这里就是开书名号之前
          edits.push({ removes: unit, stars: unit.length, at: tokens[end].to });
        } else if (isOpen(tokens[first - 1]) && tokens[first - 1].to === tokens[first].from && cells(tokens[end + 1]) > 0) {
          // 开书名号后紧跟的 *（【*說文】、《*正字通》）：挪到开书名号前
          edits.push({ removes: unit, stars: unit.length, at: tokens[first - 1].from });
        } else { i = end + 1; continue; }
        count += unit.length;
        i = end + 1;
      }
      if (!edits.length) return line;
      const removed = new Set<number>();
      const insert = new Map<number, number>();
      for (const e of edits) {
        for (const t of e.removes) for (let p = t.from; p < t.to; p++) removed.add(p);
        insert.set(e.at, (insert.get(e.at) ?? 0) + e.stars);
      }
      let next = "";
      for (let p = 0; p < head.length; p++) {
        if (insert.has(p)) { next += "*".repeat(insert.get(p)!); insert.delete(p); }
        if (!removed.has(p)) next += head[p];
      }
      for (const n of insert.values()) next += "*".repeat(n);
      return next + tail;
    })
    .join("\n");
  return { text: out, count };
}
