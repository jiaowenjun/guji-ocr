// 编辑器行内提示：在给定源码偏移处画一个可点击的小标记。提示内容由外部算好（如原图空格检测），
// 这里只负责显示、随编辑移动位置，以及点击后插入文本或定位光标。
import { Facet, RangeSetBuilder, StateField, type Extension } from "@codemirror/state";
import { Decoration, EditorView, WidgetType } from "@codemirror/view";

export interface InlineHint {
  /** 标记所在的 UTF-16 偏移（当前文档） */
  pos: number;
  /** 悬停说明 */
  title: string;
  /** 点击时在此处插入的文本；缺省表示落点不确定，点击只把光标移到这里 */
  insert?: string;
}

/** 当前这批提示（偏移相对传入时的文档）。放进 extensions 随每次渲染重配即可，不必拿到编辑器实例。 */
const hintFacet = Facet.define<readonly InlineHint[], readonly InlineHint[]>({ combine: (values) => values[0] ?? [] });
export const inlineHintsOf = (hints: readonly InlineHint[]): Extension => hintFacet.of(hints);

class HintWidget extends WidgetType {
  readonly hint: InlineHint;
  constructor(hint: InlineHint) { super(); this.hint = hint; }
  eq(other: HintWidget) { return other.hint === this.hint; }
  toDOM() {
    const el = document.createElement("span");
    el.className = "cm-guji-hint" + (this.hint.insert === undefined ? " cm-guji-hint-uncertain" : "");
    el.title = this.hint.title;
    el.dataset.pos = String(this.hint.pos);
    el.textContent = this.hint.insert === undefined ? "*?" : "*";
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
  // 同一位置只画一个标记，能插入的优先
  const ordered = [...hints].sort((a, b) => a.pos - b.pos || Number(a.insert === undefined) - Number(b.insert === undefined));
  const builder = new RangeSetBuilder<Decoration>();
  for (const [k, hint] of ordered.entries()) {
    if (k > 0 && ordered[k - 1].pos === hint.pos) continue;
    builder.add(hint.pos, hint.pos, Decoration.widget({ widget: new HintWidget(hint), side: -1 }));
  }
  return builder.finish();
});

const hintClicks = EditorView.domEventHandlers({
  mousedown(event, view) {
    const el = event.target instanceof HTMLElement ? event.target.closest<HTMLElement>(".cm-guji-hint") : null;
    if (!el) return false;
    event.preventDefault();
    const pos = Number(el.dataset.pos);
    const hints = view.state.field(hintField);
    const hint = hints.find((h) => h.pos === pos && h.insert !== undefined) ?? hints.find((h) => h.pos === pos);
    if (!hint) return true;
    const from = Math.max(0, Math.min(hint.pos, view.state.doc.length));
    const insert = hint.insert ?? "";
    view.dispatch({
      ...(insert ? { changes: { from, insert } } : {}),
      selection: { anchor: from + insert.length },
      scrollIntoView: true,
    });
    view.focus();
    return true;
  },
});

export const gujiInlineHints: Extension = [hintField, hintDecorations, hintClicks];
