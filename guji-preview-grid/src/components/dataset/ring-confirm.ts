// 点「格式化」时先做的一步：把未录的圈注预览逐个确认掉，再格式化——圈注各占一个大字格，折行分列要算上它们。
// 与在原图上从上到下逐个左键的结果相同：每补一个，其余圈注的落点和标签按补上之后的文本重算（一叠圈里上面补的是
// 空的 #()，下面按位次推定的标签就不再给，下面补的也是空的 #()）。按最初那批提示一次拼出来会差在这里。
// 这一步的改动报给自动保存，单独写盘、逐处记入草稿变动历史（事件名 input.ring-confirm）。纯函数。
import type { DocChange } from "@/components/editor/edit-ops";
import type { RingHint } from "./circled-labels";
import { ringKey } from "./ring-previews";

/** 自动确认圈注预览在草稿变动历史里的事件名；逐个左键确认的仍是 input.hint */
export const RING_CONFIRM_EVENT = "input.ring-confirm";

/** 一次「把未录的圈注预览都确认掉」 */
export interface RingAccept {
  /** 确认之后的文本 */
  text: string;
  /** 依次施行就得到 text：把 text 插在 at，at 是前面几处补上之后的位置 */
  inserts: readonly { at: number; text: string }[];
  /** 补了几处 */
  count: number;
  /** 其中补的是空的 #() 的：标签等读者对照原图填写 */
  empty: number;
  /** 其中落点拿不准的：补在候选里最靠前的一处，补后要核对 */
  uncertain: number;
}

/** 还没录、又可以补的圈注：已录的、已补了空 #() 的、找不到落点的除外。按插入位置排，同一处叠放的自上而下 */
const pendingRings = (hints: readonly RingHint[]) =>
  hints.filter((hint) => !hint.done && !hint.open && hint.insertAt !== null)
    .sort((a, b) => a.insertAt! - b.insertAt! || a.stack - b.stack);

/** recompute 给出一份文本上的全部提示（右键删除过的预览不该在里面，hints 里也没有） */
export function acceptRingPreviews(
  text: string, hints: readonly RingHint[], recompute: (text: string) => readonly RingHint[],
): RingAccept {
  const done: Array<{ at: number; text: string; hint: RingHint }> = [];
  // 补过的圈不再补：重算后它若仍是待补（对齐没认出来），再补就是重复。圈的个数有限，总会停
  const seen = new Set<string>();
  let source = text, current = hints;
  for (;;) {
    const next = pendingRings(current).find((hint) => !seen.has(ringKey(hint.ring)));
    if (!next) break;
    const { insertAt, insert } = next;
    seen.add(ringKey(next.ring));
    done.push({ at: insertAt!, text: insert, hint: next });
    source = source.slice(0, insertAt!) + insert + source.slice(insertAt!);
    current = recompute(source);
  }
  return {
    text: source,
    inserts: done.map(({ at, text: insert }) => ({ at, text: insert })),
    count: done.length,
    empty: done.filter(({ text: insert }) => insert.trim() === "#()").length,
    uncertain: done.filter(({ hint }) => !hint.certain).length,
  };
}

/** 这一步报给自动保存的逐处改动：每一处一条，事件名记 input.ring-confirm（与逐个左键的 input.hint 区分开） */
export function ringConfirmChanges(accept: RingAccept, now = Date.now()): DocChange[] {
  return accept.inserts.map(({ at, text }) => ({ ops: [{ from: at, to: at, insert: text }], event: RING_CONFIRM_EVENT, t: now }));
}

/** 操作通知里说明这一步 */
export function ringAcceptNote(accept: RingAccept): string {
  const left = [
    accept.empty ? `${accept.empty} 处补的是空的 #()，标签待填` : "",
    accept.uncertain ? `${accept.uncertain} 处落点拿不准，请核对位置` : "",
  ].filter(Boolean);
  return `先确认 ${accept.count} 处圈注${left.length ? `（${left.join("；")}）` : ""}`;
}
