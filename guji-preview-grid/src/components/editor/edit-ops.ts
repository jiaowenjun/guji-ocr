// 编辑器向宿主上报的文档变动的数据形状：自动保存（autosave.ts）、草稿变动历史的写入端
// （scripts/dataset-save-plugin.ts）共用。纯数据，不依赖任何别的模块。

/** 一处改动：把 [from, to) 的文本换成 insert。位置是 UTF-16 偏移，与编辑器一致 */
export interface EditOp {
  from: number;
  to: number;
  insert: string;
}

/** 编辑器里的一个事务：若干处改动，以及引发它的事件——CodeMirror 的 userEvent
 *  （input.type 键入与输入法、delete.* 删除、paste 粘贴、undo／redo、input.hint 点提示补字；
 *  自定义键位和 vim 的一部分改动没有事件名，记 null）。t 是变动发生的时刻（毫秒时间戳）。
 *  ops 按顺序施行：一处改完再改下一处，所以同一次事务里有多处时，后面各处的位置已经计入了前面各处的增减
 *  （编辑器给出的位置都相对改动前的全文，上报时换算过，见 changes.ts） */
export interface DocChange {
  ops: EditOp[];
  event: string | null;
  t: number;
}
