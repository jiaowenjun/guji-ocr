// 工具栏「《》→【】」（书名号归一化）：把本页的书名号 《書名》 换成书名框 【書名】。
// 站点转录把书名写作 《》（词法里是不占格的标点）；原书里书名与注家标签是同一种黑框，标准写法是 【】。
// 「格式化」不做这一步（它只把 〔〕 改成 【】）：由人对照原图后点。注释不动——整行注释、行内第一个 // 起到行尾，同 formatBrackets。
//
// 只换成对的：开着的书名框是谁开的，按词法（inline-tokens.ts、gj2ir.ts）的同一套状态走。
//   - 《 开的框由它的 》 收：两个都换。书名跨到下一页的，本页只剩开括号也换（框开到页尾）。
//   - 【〔 开的框里的书名号不换：站点有 【說文》長箋】 这种混写，换了会把一个框裂成两个。
//   - 没有开括号配对的 》 不换，只有一种例外：页首第一行正文里、前面带着字的，是上一页书名的收尾
//     （上一页的 《 不在本页），换成 】 之后渲染成上边开口的续框。
// 没换的个数报给调用方。纯函数；位置是 UTF-16 偏移，与编辑器一致。
import type { EditOp } from "@/components/editor/edit-ops";

export type TitleMarkPlan =
  /** ops 逐处把一个书名号换成书名框（等长，别处的位置不挪；位置从小到大）；count 是换了几处书名
   *  （一对计一处，跨页的孤括号各计一处，同 formatBrackets）；left 是正文里没换的书名号个数 */
  | { kind: "replace"; ops: readonly EditOp[]; count: number; left: number }
  /** 不换及原因 */
  | { kind: "skip"; reason: string };

/** 页码行：其后是另一页的页首（gj2ir 在这里清掉上一页的待归属文字，书名框本身跨页留着） */
const PAGE_MARK = /^\s*@\d+\s*(?:\/\/.*)?$/;
/** 书名框的四种写法里，这个字是开框还是闭框 */
const FRAME_OPEN = "【〔", FRAME_CLOSE = "】〕";

/** 页首第一行正文里第 i 个字是不是上一页书名的收尾：换成 】 之后，词法按孤儿闭括号把它此前的字算作续框——
 *  前面有字（行首就是它的不算）；它是本行的第一个框号（本行前面已经有过一对的，后面多出来的是不成对的）；
 *  它之后、下一个开框之前没有别的闭框（文》雘字註】 整段在上一页开着的框里） */
const isContinuation = (body: string, i: number) =>
  /^\s*\S/.test(body.slice(0, i)) && !/[《》【〔】〕#]/.test(body.slice(0, i)) && !/^[^【〔#]*[】〕]/.test(body.slice(i + 1));

export function planTitleMarks(text: string): TitleMarkPlan {
  const ops: EditOp[] = [];
  let open = 0, close = 0, left = 0;
  // frame：开着的书名框是谁开的——site 是本页的《，standard 是【〔；head：还在这一页的第一行正文上
  let frame: "none" | "site" | "standard" = "none";
  let head = true;
  let base = 0;
  for (const line of text.split("\n")) {
    if (PAGE_MARK.test(line)) {
      head = true;
    } else {
      // 整行注释不动；行内第一个 // 起到行尾是注释，也不动
      const mark = line.indexOf("//");
      const body = mark < 0 ? line : line.slice(0, mark);
      for (let i = 0; i < body.length; i++) {
        const ch = body[i]!;
        const at = base + i;
        if (ch === "《" && frame !== "standard") {
          ops.push({ from: at, to: at + 1, insert: "【" });
          open += 1; frame = "site";
        } else if (ch === "》" && (frame === "site" || (frame === "none" && head && isContinuation(body, i)))) {
          ops.push({ from: at, to: at + 1, insert: "】" });
          close += 1; frame = "none";
        } else {
          if (FRAME_OPEN.includes(ch)) frame = "standard";
          else if (FRAME_CLOSE.includes(ch)) frame = "none";
          if (ch === "《" || ch === "》") left += 1;
        }
      }
      if (body.trim()) head = false;
    }
    base += line.length + 1;
  }
  if (!ops.length) return { kind: "skip", reason: left ? `${left} 个《》不成对，没换` : "没有《》" };
  return { kind: "replace", ops, count: Math.max(open, close), left };
}
