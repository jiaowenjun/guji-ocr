// 编辑器向宿主上报的文档变动：自动保存与草稿变动历史共用的数据形状，以及从事务里取出它们的办法。
import { Transaction } from "@codemirror/state";
import { ExternalChange } from "@uiw/react-codemirror";
import type { DocChange, EditOp } from "./edit-ops";

export type { DocChange, EditOp } from "./edit-ops";

/** 一组事务里编辑器内发生的改动。宿主经 value 覆写全文的不算——那是换页或格式化的结果，
 *  不是用户的一步操作。 */
export function changesOf(transactions: readonly Transaction[]): DocChange[] {
  const changes: DocChange[] = [];
  const now = Date.now();
  for (const tr of transactions) {
    if (!tr.docChanged || tr.annotation(ExternalChange)) continue;
    const ops: EditOp[] = [];
    // 同一次改动里各处的位置都相对改动前的全文；草稿变动历史是把 ops 按顺序施行到上一处改完的文本上
    // （见 edit-ops.ts）。所以后面各处要加上前面各处的净增减——单处改动时两者相同，多处时就差在这里
    let shift = 0;
    tr.changes.iterChanges((from, to, _fromA, _toB, inserted) => {
      if (from === to && inserted.length === 0) return;
      const insert = inserted.toString();
      ops.push({ from: from + shift, to: to + shift, insert });
      shift += insert.length - (to - from);
    });
    if (ops.length) changes.push({ ops, event: tr.annotation(Transaction.userEvent) ?? null, t: now });
  }
  return changes;
}
