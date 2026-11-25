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
    tr.changes.iterChanges((from, to, _fromA, _toB, inserted) => {
      if (from !== to || inserted.length > 0) ops.push({ from, to, insert: inserted.toString() });
    });
    if (ops.length) changes.push({ ops, event: tr.annotation(Transaction.userEvent) ?? null, t: now });
  }
  return changes;
}
