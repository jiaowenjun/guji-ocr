// 编辑器行内提示：在给定源码偏移处画一个可点击的小标记。提示内容由外部算好（如原图空格检测、原图圈注），
// 这里只负责显示、随编辑移动位置，以及鼠标操作：左键插入文本（没有可补的内容时只定位光标），
// 右键把提示交还外部删除。
import { Facet, RangeSetBuilder, StateField, Transaction, type Extension } from "@codemirror/state";
import { Decoration, EditorView, WidgetType } from "@codemirror/view";

export interface InlineHint {
  /** 不随文档改动变化的标识（位置会变）；右键回调按它区分是哪个提示 */
  id?: string;
  /** 标记所在的 UTF-16 偏移（当前文档） */
  pos: number;
  /** 悬停说明 */
  title: string;
  /** 左键点击时在此处插入的文本；缺省表示没有可补的内容，点击只把光标移到这里 */
  insert?: string;
  /** 落点不确定（这里只是候选区间的开头）：画成浅色的 *?，补上后要核对位置 */
  uncertain?: boolean;
  /** 圈注预览：标记显示补上去的源码 #(标签)（缺省画 *）；要另起一行的，前面带一个 ↵ */
  ring?: true;
  /** 插入后光标落在插入文本的第几个字符之后；缺省是末尾（补空的 #() 时放进括号里） */
  caret?: number;
}

type Dismiss = (hint: InlineHint) => void;

/** 当前这批提示（偏移相对传入时的文档）与右键回调。放进 extensions 随每次渲染重配即可，不必拿到编辑器实例。 */
const hintFacet = Facet.define<readonly InlineHint[], readonly InlineHint[]>({ combine: (values) => values[0] ?? [] });
const dismissFacet = Facet.define<Dismiss | undefined, Dismiss | undefined>({ combine: (values) => values[0] });
export const inlineHintsOf = (hints: readonly InlineHint[], onDismiss?: Dismiss): Extension => [
  hintFacet.of(hints), dismissFacet.of(onDismiss),
];

const looksUncertain = (hint: InlineHint) => Boolean(hint.uncertain) || hint.insert === undefined;

/** 标记元素带着自己的提示：同一位置只画得出一个标记，右键要还的正是画出来的这个 */
interface HintMark extends HTMLElement { hint: InlineHint }

class HintWidget extends WidgetType {
  readonly hint: InlineHint;
  constructor(hint: InlineHint) { super(); this.hint = hint; }
  eq(other: HintWidget) { return other.hint === this.hint; }
  toDOM() {
    const el = document.createElement("span") as HintMark;
    const uncertain = looksUncertain(this.hint);
    el.className = "cm-guji-hint" + (this.hint.ring ? " cm-guji-hint-ring" : "") + (uncertain ? " cm-guji-hint-uncertain" : "");
    el.title = this.hint.title;
    el.dataset.pos = String(this.hint.pos);
    el.hint = this.hint;
    const insert = this.hint.insert ?? "";
    el.textContent = this.hint.ring ? (insert.startsWith("\n") ? "↵" : "") + insert.trim() : uncertain ? "*?" : "*";
    return el;
  }
  // 小组件内的事件默认被编辑器忽略；标记要可点，须声明事件归编辑器处理
  ignoreEvent() { return false; }
}

const hintField = StateField.define<readonly InlineHint[]>({
  create: (state) => state.facet(hintFacet),
  update(hints, tr) {
    const next = tr.state.facet(hintFacet);
    if (next !== tr.startState.facet(hintFacet)) return next;
    // 文档变动后旧提示先跟着走，等外部按新文本算出的一批到达
    return tr.docChanged ? hints.map((hint) => ({ ...hint, pos: tr.changes.mapPos(hint.pos) })) : hints;
  },
});

const hintDecorations = EditorView.decorations.from(hintField, (hints) => {
  // 同一位置只画一个标记，落点确定的优先
  const ordered = [...hints].sort((a, b) => a.pos - b.pos || Number(looksUncertain(a)) - Number(looksUncertain(b)));
  const builder = new RangeSetBuilder<Decoration>();
  for (const [k, hint] of ordered.entries()) {
    if (k > 0 && ordered[k - 1].pos === hint.pos) continue;
    builder.add(hint.pos, hint.pos, Decoration.widget({ widget: new HintWidget(hint), side: -1 }));
  }
  return builder.finish();
});

const markOf = (target: EventTarget | null) =>
  (target instanceof Element ? target.closest<HintMark>(".cm-guji-hint") : null)?.hint;

const hintClicks = EditorView.domEventHandlers({
  // 只认左键。右键的按下不算点击；mac 上 Ctrl-点按等同右键（随后触发 contextmenu），同样不算
  mousedown(event, view) {
    if (event.button !== 0 || event.ctrlKey) return false;
    const hint = markOf(event.target);
    if (!hint) return false;
    event.preventDefault();
    const from = Math.max(0, Math.min(hint.pos, view.state.doc.length));
    const insert = hint.insert ?? "";
    view.dispatch({
      ...(insert ? { changes: { from, insert } } : {}),
      // 记下这是点提示补的字：草稿变动历史里与键入区分
      ...(insert ? { annotations: Transaction.userEvent.of("input.hint") } : {}),
      // 光标落在插入文本之后；补的是空的 #() 时放进括号里
      selection: { anchor: from + (insert ? hint.caret ?? insert.length : 0) },
      scrollIntoView: true,
    });
    view.focus();
    return true;
  },
  // 右键：交还外部删除这个提示，不弹系统菜单。没有回调时照常交给浏览器
  contextmenu(event, view) {
    const hint = markOf(event.target), onDismiss = view.state.facet(dismissFacet);
    if (!hint || !onDismiss) return false;
    // 同一位置叠着的几个提示一起还回去：屏幕上只有一个标记，删掉的就是这一处
    for (const other of view.state.field(hintField)) if (other.pos === hint.pos) onDismiss(other);
    return true;
  },
});

export const gujiInlineHints: Extension = [hintField, hintDecorations, hintClicks];
