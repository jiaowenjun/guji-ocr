// 编辑器快捷键：
// Ctrl-J 下一行并入本行末尾——清除正文后的半角尾空白和下行行首 Tab，
//   下行行首半角空格逐个转为 *，保留所有占位空格；光标落在接缝处。
// Ctrl-O 光标后插换行、光标不动（emacs open-line / 原生 NSTextView 语义，
//   新空行在下方；行中按即劈行）；Ctrl-Alt-O 本行上方插空行，光标不动
//   （列不变，随本行下移）。
// Ctrl-U 删光标到行首；已在行首时删前一换行（对称语义，同 CM deleteToLineStart；
//   macOS 文本系统无 ^U 原生绑定——那是 readline 键位——故须自实现）。
// ←/→ 按字格移动：跳过不占格的源字符（清洗标点、【】〔〕、#、注释、换行），
//   光标总停在一个占格单位之后；Shift 扩选区仍逐字符。见 moveByCell。
// Ctrl-K/A/E/F/B/N/P/D/H/T/V/W 等 emacs 键位经 WKWebView 原生生效，无需绑定——
//   Ctrl-B/F 有意保持原生逐字符，用于在标点间精细定位光标。
// Alt/Option-Z 插入 #(增)，Alt/Option-X 插入 □，Alt/Option-数字插入 #(数字)
//   （如 Alt-1 → #(1)）；原生布局字符（≈/Ω/¡…）经 beforeinput 兜底吞掉。
// 正文里键入的空格直接落成占格 *，注释里与页码行上的空格照原样保留；见 spaceToStar。
import { EditorSelection, EditorState, Prec, type ChangeSpec, type Text } from "@codemirror/state";
import { EditorView, ViewPlugin, keymap, type Command } from "@codemirror/view";
import { gjSourceLines } from "@/ir/gj2ir";
import { compileProfile } from "@/ir/profile";
import { GUJI_PROFILE } from "@/ir/types";
import { scanInline } from "@/parser/inline-tokens";

const joinNextLine: Command = (view) => {
  const { state } = view;
  const line = state.doc.lineAt(state.selection.main.head);
  if (line.to === state.doc.length) return false; // 已是末行
  const next = state.doc.lineAt(line.to + 1);
  const trailing = line.text.match(/[ \t]+$/)?.[0].length ?? 0;
  const leading = next.text.match(/^[ \t]*/)![0];
  const joinAt = Math.max(line.to - trailing, line.from + line.text.match(/^[ \t]*/)![0].length);
  // 纯半角空格行也有占位；下行行首空格显式化，避免并入行中后折叠或清除。
  view.dispatch({
    changes: { from: joinAt, to: next.from + leading.length, insert: leading.replace(/ /g, "*").replace(/\t/g, "") },
    selection: { anchor: joinAt },
    scrollIntoView: true,
  });
  return true;
};

const openLineBelow: Command = (view) => {
  const { head } = view.state.selection.main;
  // 光标处插换行、光标不动（位于插入点的选区按映射保持原位）
  view.dispatch({ changes: { from: head, insert: "\n" } });
  return true;
};

const insertLineAboveKeepCursor: Command = (view) => {
  const { state } = view;
  const { head } = state.selection.main;
  const line = state.doc.lineAt(head);
  // 行首前插换行；本行整体下移一行，光标 +1 即保持原列不动
  view.dispatch({
    changes: { from: line.from, insert: "\n" },
    selection: { anchor: head + 1 },
  });
  return true;
};

function insertSnippet(view: EditorView, text: string) {
  const { from, to } = view.state.selection.main;
  view.dispatch({
    changes: { from, to, insert: text },
    selection: { anchor: from + text.length },
    scrollIntoView: true,
  });
}

// Alt 插入类不能走 keymap 键名匹配：macOS 上纯 Option 组合的 event.key 是
// 产生的字符（Option+1 = ¡），CM6 对 mac 纯 Alt 又不做 base 键回退——绑
// "Alt-1" 永不命中，绑 "Alt-¡" 则随键盘布局漂移。改按物理键 event.code
// 判定，布局无关。
// 另外 WKWebView/输入注入管线（CDP text 等）对 Option 组合的字符插入可能
// 绕过 keydown preventDefault 直插文本（实测 Alt-X 出 ≈□），在 beforeinput
// 再拦一道——只吞 Alt 按住时的 US 布局 Option 字符（皆为快捷键键位的产物，
// .gj 文本中不会合法出现）。
const altInserts: Record<string, string | undefined> = { KeyZ: "#(增)", KeyX: "□" };
const optionChars = new Set(["≈", "Ω", "¡", "™", "£", "¢", "∞", "§", "¶", "•", "ª"]);

function altSnippet(code: string): string | undefined {
  const digit = /^Digit([1-9])$/.exec(code);
  return digit ? `#(${digit[1]})` : altInserts[code];
}

// macOS WebKit 会先把 Option 数字交给拼音，才发 keydown（keyCode=229）。
// 取消该事件后，输入法仍留着数字；下次 ⌘S 会在保存 keydown 之前写入
// 不可取消的组合文本「4 s」。blur/focus（含异步）及重挂 DOM 均无法清理。
// 必须在单独的 Option keydown 时暂关原生输入，让数字走普通快捷键路径。
// 只覆写 DOM 属性，不改 editable facet（facet 保持 true）：经原生键盘验收的是这条
// 路径，见 docs/development/editor-ime-shortcuts.md。
const optionInputGuard = ViewPlugin.fromClass(class {
  suspended = false;
  private readonly view: EditorView;
  private readonly macWebKit: boolean;

  constructor(view: EditorView) {
    this.view = view;
    const nav = view.dom.ownerDocument.defaultView!.navigator;
    this.macWebKit = /Mac/.test(nav.platform) && /AppleWebKit/.test(nav.userAgent)
      && !/Chrome|Chromium|Edg\//.test(nav.userAgent);
  }

  private suspend(value: boolean) {
    if (this.suspended === value) return;
    this.suspended = value;
    this.view.dispatch({}); // 让 contentAttributes 同步到 DOM，保留焦点和选区
  }

  keydown(event: KeyboardEvent) {
    const plainAlt = event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey;
    if (this.suspended) {
      // 未绑定按键恢复原生行为；切换修饰键（如 Ctrl-Alt-F）、Esc 也立即释放。
      if (!plainAlt || (event.key !== "Alt" && altSnippet(event.code) === undefined)) this.suspend(false);
    } else if (this.macWebKit && event.key === "Alt" && plainAlt
      && !event.isComposing && !this.view.compositionStarted
      && this.view.state.facet(EditorView.editable)) {
      this.suspend(true);
    }
    return false;
  }

  keyup(event: KeyboardEvent) {
    if (event.key === "Alt" || !event.altKey) this.suspend(false);
    return false;
  }

  blur() {
    this.suspend(false); // 窗口/控件切换可能丢失 Option keyup
    return false;
  }
}, {
  eventHandlers: {
    keydown(event) { return this.keydown(event); },
    keyup(event) { return this.keyup(event); },
    blur() { return this.blur(); },
  },
  provide: (plugin) => EditorView.contentAttributes.of((view) =>
    view.plugin(plugin)?.suspended ? { contenteditable: "false", tabindex: "0" } : null),
});

const altInsertHandler = EditorView.domEventHandlers({
  keydown(event, view) {
    if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return false;
    if (event.isComposing || view.compositionStarted) return false;
    const text = altSnippet(event.code);
    if (text === undefined) return false;
    event.preventDefault();
    insertSnippet(view, text);
    return true;
  },
  beforeinput(event) {
    // InputEvent 无 altKey 可读（修饰键非 UIEvent 属性），按字符判——
    // 全组皆为快捷键键位的布局产物，.gj 文本不会合法包含
    if (event.inputType === "insertText" && event.data != null && optionChars.has(event.data)) {
      event.preventDefault();
      return true;
    }
    return false;
  },
});

const killToLineStart: Command = (view) => {
  const sel = view.state.selection.main;
  if (!sel.empty) {
    view.dispatch({ changes: { from: sel.from, to: sel.to } });
    return true;
  }
  const line = view.state.doc.lineAt(sel.head);
  const from = sel.head > line.from ? line.from : Math.max(0, sel.head - 1);
  if (sel.head === from) return false;
  view.dispatch({ changes: { from, to: sel.head } });
  return true;
};

// ---- 按字格移动 ----

/** 占格单位的源码区间（UTF-16 半开，升序）。口径与 gj2ir 一致：scanInline 的 text/circle
 *  记号、且经 profile 清洗后仍有字（空位 *、全角空格、○、PUA 补字都算；圈注/合字 #(…) 整体一格）。
 *  与 gj2ir 的差别：首个 @页声明之前的正文也算单位——无页声明的片段仍能按字移动。 */
export interface CellUnits {
  starts: number[];
  ends: number[];
}

// 允许行首缩进：gjSourceLines 给出的页码行已去掉缩进，spaceKept 拿整行原文来判时还带着。
const PAGE_MARKER = /^[ \t]*@\d+\s*(?:\/\/.*)?$/;
const cleanText = compileProfile(GUJI_PROFILE);
const unitCache = new WeakMap<Text, CellUnits>();

export function cellUnits(doc: Text): CellUnits {
  const cached = unitCache.get(doc);
  if (cached) return cached;
  const units: CellUnits = { starts: [], ends: [] };
  for (const line of gjSourceLines(doc.toString())) {
    if (PAGE_MARKER.test(line.text)) continue;
    for (const t of scanInline(line.text).tokens) {
      if (t.kind !== "circle" && !(t.kind === "text" && cleanText(t.text).cells.length)) continue;
      units.starts.push(line.from + t.from);
      units.ends.push(line.from + t.to);
    }
  }
  unitCache.set(doc, units);
  return units;
}

/** 升序数组中首个 >= x 的下标（无则 length） */
function lowerBound(xs: number[], x: number): number {
  let lo = 0, hi = xs.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (xs[mid] < x) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

/** 向后：落到「起点不早于光标」的首个单位之后——光标在合字/空格串内部时视为已在该格，
 *  不原地空按。向前：落到「终点早于光标」的末个单位之后。中间的标点、书名号、空行一并越过。
 *  选区非空时收拢到对应一端（同 CM 默认）；前后已无单位时交还 CM 逐字符移动。 */
function moveByCell(forward: boolean): Command {
  return (view) => {
    const { state } = view;
    const { starts, ends } = cellUnits(state.doc);
    let moved = false;
    const ranges = state.selection.ranges.map((range) => {
      if (!range.empty) {
        moved = true;
        return EditorSelection.cursor(forward ? range.to : range.from);
      }
      const i = forward ? lowerBound(starts, range.head) : lowerBound(ends, range.head) - 1;
      if (i < 0 || i >= ends.length) return range;
      moved = true;
      return EditorSelection.cursor(ends[i]);
    });
    if (!moved) return false;
    view.dispatch({
      selection: EditorSelection.create(ranges, state.selection.mainIndex),
      scrollIntoView: true,
      userEvent: "select",
    });
    return true;
  };
}

export const cursorCellLeft = moveByCell(false);
export const cursorCellRight = moveByCell(true);

// ---- 键入的空格落成 * ----

/** 这一处的空格是否照原样保留：注释里（行内首个 // 之后，含 // 本身）、页码声明行上。
 *  口径同格式化（formatSpaces）与词法（scanInline）：正文里的空格占格，页码行的缩进、
 *  注释里的空白不属于正文。 */
export function spaceKept(doc: Text, pos: number): boolean {
  const line = doc.lineAt(pos);
  if (PAGE_MARKER.test(line.text)) return true;
  const ci = line.text.indexOf("//");
  return ci >= 0 && pos > line.from + ci;
}

// 挂在事务上而不拦 Space 的 keydown：Safari＋拼音下按键可能先经过输入法（见 optionInputGuard），
// 这里不碰那条管线，只改写编辑器收到的那一次键入——注入输入（CDP insertText 等）因此同样生效。
// 只有编辑器记作 input.type 的改动（用户键入）经过这里：输入法组合（input.type.compose）与粘贴不改。
// 半角之外还认两种，都是保险：不换行空格（WebKit 的空白重平衡只在折叠空白的元素里做，编辑器的行是
// pre-wrap、正常不会替入）与输入法的全角空格——格式化时它们本来也都是 *。
const SPACE = /^[ \u00a0\u3000]$/;

export const spaceToStar = EditorState.transactionFilter.of((tr) => {
  if (!tr.isUserEvent("input.type") || tr.isUserEvent("input.type.compose")) return tr;
  let hit = false;
  const changes: ChangeSpec[] = [];
  tr.changes.iterChanges((from, to, _fromA, _toB, inserted) => {
    if (SPACE.test(inserted.toString()) && !spaceKept(tr.startState.doc, from)) {
      hit = true;
      changes.push({ from, to, insert: "*" });
    } else {
      changes.push({ from, to, insert: inserted });
    }
  });
  if (!hit) return tr;
  // * 与换掉的空格等长，原事务算好的选区与滚动照用；仍记作键入，撤销时与前后打的字并成一步
  return { changes, selection: tr.selection, scrollIntoView: tr.scrollIntoView, userEvent: "input.type" };
});

export const gujiKeymap = [
  Prec.highest(optionInputGuard),
  Prec.highest(
    keymap.of([
      { key: "Ctrl-j", run: joinNextLine },
      { key: "Ctrl-o", run: openLineBelow },
      { key: "Ctrl-Alt-o", run: insertLineAboveKeepCursor },
      { key: "Ctrl-u", run: killToLineStart },
      // 不设 shift：Shift-←/→ 落回 CM 默认逐字符扩选，避免选区连带标点、输入即删书名号
      { key: "ArrowLeft", run: cursorCellLeft },
      { key: "ArrowRight", run: cursorCellRight },
    ]),
  ),
  altInsertHandler,
  spaceToStar,
];
