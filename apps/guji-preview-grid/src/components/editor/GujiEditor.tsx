// 左侧 .gj 编辑器：CodeMirror 6 + Guji 语法高亮
import { useImperativeHandle, useRef, type Ref } from "react";
import CodeMirror, { type ReactCodeMirrorRef } from "@uiw/react-codemirror";
import { EditorView, keymap } from "@codemirror/view";
import { Transaction } from "@codemirror/state";
import { syntaxHighlighting } from "@codemirror/language";
import { changesOf, type DocChange } from "./changes";
import type { EditOp } from "./edit-ops";
import { gujiHighlight, gujiLanguage } from "./guji-language";
import { gujiKeymap } from "./keymap";
import { gujiInlineHints, inlineHintsOf, type InlineHint } from "./inline-hints";
import { gujiLargeCharDecoration } from "./large-char-decoration";

const BASIC_SETUP = { highlightActiveLine: true, foldGutter: false } as const;

export interface GujiEditorHandle {
  /** 每次调用都定位、滚入视口并聚焦；重复位置也作为一次新命令执行。 */
  revealPosition(position: number): void;
  /** 在指定位置插入文本，光标落在插入文本之后；位置按当前文档范围截取。
   *  event 是这次改动的事件名（草稿变动历史里据此区分来源），缺省为点提示补字。
   *  replace 给了 to 就把 [position, to) 换成这段文本（一次改动，撤销一步还原）；caret 是光标落在插入文本的第几个字符之后（缺省末尾） */
  insertText(position: number, text: string, event?: string, replace?: { to?: number; caret?: number }): void;
  /** 当前的全文与主选区 [from, to)（源文本偏移，from ≤ to；没有选区时两头相等）。编辑器没挂上返回 null */
  snapshot(): { doc: string; from: number; to: number } | null;
  /** 在若干位置各插入同一段文本：一次改动，撤销一步还原；位置按当前文档范围截取，同一处只插一次。
   *  caret 是做完后光标的位置（按改后的文本算）；event 是这次改动的事件名 */
  insertTextAt(positions: readonly number[], text: string, caret: number, event: string): void;
  /** 在若干处各做一次替换：一次改动，撤销一步还原。ops 的位置都按当前文档算、互不重叠，先后无关；
   *  光标留在原处、视口不滚（整页的改动与光标在哪无关）。event 是这次改动的事件名 */
  replaceAt(ops: readonly EditOp[], event: string): void;
}

export function GujiEditor({
  ref,
  value,
  onChange,
  onDocChange,
  theme = "light",
  onCursor,
  onFormat,
  hints,
  onDismissHint,
}: {
  ref?: Ref<GujiEditorHandle>;
  value: string;
  /** 文档变了回调（最新全文） */
  onChange: (value: string) => void;
  /** 编辑器里每一步改动的逐处细节（宿主经 value 覆写全文的不报）；onChange 之后、同一次更新里调用 */
  onDocChange?: (changes: readonly DocChange[]) => void;
  /** 编辑器外观（语法高亮颜色经 CSS 变量自动随 .dark 切换，此处控制编辑器底色/选区） */
  theme?: "light" | "dark";
  /** 光标移动回调（源文本偏移，选区取 head）——供渲染列联动高亮 */
  onCursor?: (pos: number) => void;
  /** Ctrl-Alt-F 格式化（父级实现：归一 + 保存） */
  onFormat?: () => void;
  /** 行内提示（偏移相对当前 value）；左键点标记可插入文本或定位 */
  hints?: readonly InlineHint[];
  /** 右键点提示时调用，由外部决定如何删除；缺省时右键照常弹系统菜单 */
  onDismissHint?: (hint: InlineHint) => void;
}) {
  const codeMirrorRef = useRef<ReactCodeMirrorRef>(null);
  useImperativeHandle(ref, () => ({
    revealPosition(position) {
      const view = codeMirrorRef.current?.view;
      if (!view) return;
      view.dispatch({
        selection: { anchor: Math.max(0, Math.min(position, view.state.doc.length)) },
        scrollIntoView: true,
      });
      view.focus();
    },
    insertText(position, text, event = "input.hint", replace) {
      const view = codeMirrorRef.current?.view;
      if (!view) return;
      const limit = view.state.doc.length;
      const from = Math.max(0, Math.min(position, limit));
      const to = Math.max(from, Math.min(replace?.to ?? from, limit));
      view.dispatch({
        changes: { from, to, insert: text },
        // 记下事件名（缺省是点提示补的字）：草稿变动历史里与键入区分
        annotations: Transaction.userEvent.of(event),
        selection: { anchor: from + Math.max(0, Math.min(replace?.caret ?? text.length, text.length)) },
        scrollIntoView: true,
      });
      view.focus();
    },
    snapshot() {
      const view = codeMirrorRef.current?.view;
      if (!view) return null;
      const { from, to } = view.state.selection.main;
      return { doc: view.state.doc.toString(), from, to };
    },
    insertTextAt(positions, text, caret, event) {
      const view = codeMirrorRef.current?.view;
      if (!view) return;
      const limit = view.state.doc.length;
      // 同一处只插一次；改动按位置从小到大（CodeMirror 的要求）
      const at = [...new Set(positions.map((p) => Math.max(0, Math.min(p, limit))))].sort((a, b) => a - b);
      if (!at.length) return;
      view.dispatch({
        changes: at.map((from) => ({ from, to: from, insert: text })),
        annotations: Transaction.userEvent.of(event),
        selection: { anchor: Math.max(0, Math.min(caret, limit + at.length * text.length)) },
        scrollIntoView: true,
      });
      view.focus();
    },
    replaceAt(ops, event) {
      const view = codeMirrorRef.current?.view;
      if (!view || !ops.length) return;
      const limit = view.state.doc.length;
      const clamp = (pos: number) => Math.max(0, Math.min(pos, limit));
      // 位置按当前文档范围截取
      const changes = ops.map(({ from, to, insert }) => ({ from: clamp(from), to: Math.max(clamp(from), clamp(to)), insert }));
      view.dispatch({ changes, annotations: Transaction.userEvent.of(event) });
      view.focus();
    },
  }), []);

  return (
    <CodeMirror
      ref={codeMirrorRef}
      value={value}
      onChange={onChange}
      theme={theme}
      extensions={[
        gujiKeymap,
        // Ctrl-Alt-F 格式化（每渲染重建闭包取最新 onFormat，与 extensions 现状一致）
        keymap.of([
          {
            key: "Ctrl-Alt-f",
            run: () => {
              onFormat?.();
              return true;
            },
          },
        ]),
        gujiLanguage,
        syntaxHighlighting(gujiHighlight),
        gujiLargeCharDecoration,
        // 提示随 extensions 每次渲染重配进入编辑器；@uiw 重配不影响状态字段里已映射的位置
        gujiInlineHints,
        inlineHintsOf(hints ?? [], onDismissHint),
        EditorView.lineWrapping,
      ]}
      onUpdate={(vu) => {
        if (vu.docChanged && onDocChange) {
          const changes = changesOf(vu.transactions);
          if (changes.length) onDocChange(changes);
        }
        if ((vu.selectionSet || vu.docChanged) && onCursor) {
          onCursor(vu.state.selection.main.head);
        }
      }}
      height="100%"
      className="h-full"
      basicSetup={BASIC_SETUP}
    />
  );
}
