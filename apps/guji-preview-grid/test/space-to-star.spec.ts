// @vitest-environment jsdom
// 键入的空格落成 *（keymap.ts 的 spaceToStar）：正文里换成占格，注释里与页码行上照原样保留。
import { act, createElement, createRef } from "react";
import { createRoot } from "react-dom/client";
import { EditorSelection, EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GujiEditor, type GujiEditorHandle } from "@/components/editor/GujiEditor";
import type { DocChange } from "@/components/editor/changes";
import { gujiKeymap, spaceKept } from "@/components/editor/keymap";

Object.defineProperties(Range.prototype, {
  getClientRects: { configurable: true, value: () => [] },
  getBoundingClientRect: { configurable: true, value: () => new DOMRect() },
});

const views: EditorView[] = [];
afterEach(() => {
  for (const v of views.splice(0)) v.destroy();
});

const text = (view: EditorView) => view.state.doc.toString();

/** 编辑器收到一次键入时派发的事务（同 CodeMirror 的 applyDefaultInsert：按选区替换、记 input.type、滚入视口） */
function keyIn(view: EditorView, inserted: string, userEvent = "input.type") {
  view.dispatch({ ...view.state.replaceSelection(inserted), userEvent, scrollIntoView: true });
}

function makeView(doc: string, pos = doc.length) {
  const view = new EditorView({ doc, parent: document.body, extensions: [gujiKeymap] });
  views.push(view);
  view.dispatch({ selection: { anchor: pos } });
  return view;
}

/** 在 doc 的 pos 处键入 inserted 后的全文 */
function typed(doc: string, pos: number, inserted = " ") {
  const view = makeView(doc, pos);
  keyIn(view, inserted);
  return text(view);
}

/** 模拟浏览器把字符写进 DOM：真实键入走的就是这条路（keydown → beforeinput → DOM 变更 → 编辑器读取）。
 *  只用于单行、没有语法高亮拆 span 的视图 */
async function browserType(view: EditorView, inserted: string, expected: string) {
  const { head } = view.state.selection.main;
  const line = view.state.doc.lineAt(head);
  const node = view.contentDOM.querySelector(".cm-line")!.firstChild as Text;
  const at = head - line.from;
  node.data = line.text.slice(0, at) + inserted + line.text.slice(at);
  getSelection()!.collapse(node, at + inserted.length);
  await vi.waitFor(() => expect(text(view)).toBe(expected));
}

describe("正文里键入空格落成 *", () => {
  it.each([
    ["甲乙", 1, "甲*乙"],
    ["甲乙", 0, "*甲乙"],
    ["甲乙", 2, "甲乙*"],
    ["#一部", 1, "#*一部"],
  ])("%j 的 %i 处 → %j，光标落在其后", (doc, pos, expected) => {
    const view = makeView(doc, pos);
    keyIn(view, " ");
    expect(text(view)).toBe(expected);
    expect(view.state.selection.main.head).toBe(pos + 1);
  });

  it.each([
    ["\u00a0", "不换行空格（保险）"],
    ["\u3000", "输入法的全角空格"],
  ])("%s 也落成 *（%s）", (space) => {
    expect(typed("甲乙", 1, space)).toBe("甲*乙");
  });

  it("选区被换成一个 *", () => {
    const view = makeView("甲乙丙", 2);
    view.dispatch({ selection: { anchor: 1, head: 3 } });
    keyIn(view, " ");
    expect(text(view)).toBe("甲*");
    expect(view.state.selection.main.head).toBe(2);
  });

  it.each(["\t", "甲 乙", "  "])("只有单个空格算键入空格：%j 不改", (inserted) => {
    expect(typed("甲乙", 1, inserted)).toBe(`甲${inserted}乙`);
  });

  it("多光标：各处按各自的位置判定", () => {
    const view = makeView("甲乙\n//注\n", 1);
    view.dispatch({
      changes: [{ from: 1, insert: " " }, { from: 5, insert: " " }],
      selection: EditorSelection.create([EditorSelection.cursor(2), EditorSelection.cursor(7)]),
      userEvent: "input.type",
    });
    expect(text(view)).toBe("甲*乙\n// 注\n");
  });

  it("经浏览器写进 DOM 的空格同样落成 *", async () => {
    const view = makeView("甲乙", 1);
    view.focus();
    await browserType(view, " ", "甲*乙");
    expect(view.state.selection.main.head).toBe(2);
    expect(view.contentDOM.querySelector(".cm-line")!.textContent).toBe("甲*乙");
  });
});

describe("注释与页码行里的空格照原样保留", () => {
  it.each([
    ["// 页尾待核：甲乙", 2, "//  页尾待核：甲乙"],
    ["// 页尾待核：甲乙", 8, "// 页尾待核： 甲乙"],
    ["#字//：𠀤 又作 X", 8, "#字//：𠀤  又作 X"],
  ])("%j 的 %i 处 → %j", (doc, pos, expected) => {
    const view = makeView(doc, pos);
    keyIn(view, " ");
    expect(text(view)).toBe(expected);
    expect(view.state.selection.main.head).toBe(pos + 1);
  });

  it("// 之前属于正文、之后（含 // 本身）属于注释", () => {
    expect(typed("#字//：𠀤", 2)).toBe("#字*//：𠀤");
    expect(typed("#字//：𠀤", 3)).toBe("#字/ /：𠀤");
    expect(typed("#字//：𠀤", 4)).toBe("#字// ：𠀤");
    expect(typed("#字//：𠀤", 5)).toBe("#字//： 𠀤");
  });

  it("页码声明行整行保留：页码后、缩进处、行尾注释里", () => {
    expect(typed("@330", 4)).toBe("@330 ");
    expect(typed("  @330", 1)).toBe("   @330");
    expect(typed("@330 // 注", 7)).toBe("@330 //  注");
  });

  it("注释行 // 之前的缩进是正文，照常落成 *", () => {
    expect(typed("  //注", 2)).toBe("  *//注");
  });

  it("经浏览器写进 DOM 的空格同样保留", async () => {
    const view = makeView("//：𠀤", 3);
    view.focus();
    await browserType(view, " ", "//： 𠀤");
  });
});

describe("只有键入经过这里", () => {
  it.each([["input.paste"], ["input.hint"], ["input.type.compose"], [undefined]])(
    "事件名是 %j 时空格不改",
    (event) => {
      const view = makeView("甲乙", 1);
      view.dispatch({ changes: { from: 1, insert: " " }, ...(event ? { userEvent: event } : {}) });
      expect(text(view)).toBe("甲 乙");
    },
  );

  it("输入法组合里的空格保留，组合结束后再键入照常落成 *", async () => {
    const view = makeView("甲乙", 1);
    view.focus();
    view.contentDOM.dispatchEvent(new CompositionEvent("compositionstart", { bubbles: true }));
    await browserType(view, "n i", "甲n i乙");
    await browserType(view, " ", "甲n i 乙");
    view.contentDOM.dispatchEvent(new CompositionEvent("compositionend", { data: "n i ", bubbles: true }));
    await browserType(view, " ", "甲n i *乙");
  });
});

describe("spaceKept", () => {
  //   # 字 / / ： 𠀤    ⏎  @ 3 3 0 ⏎  ␣ ␣ / / 注  ⏎
  //   0 1 2 3 4 5 6     7   8 9 … … 12 13 14 15 16 17 18
  it.each([
    [0, false], [2, false], [3, true], [4, true], [7, true],
    [8, true], [12, true],
    [13, false], [14, false], [15, false], [17, true],
  ])("多行文档的 %i 处 → %s", (pos, expected) => {
    const { doc } = EditorState.create({ doc: "#字//：𠀤\n@330\n  //注\n" });
    expect(spaceKept(doc, pos)).toBe(expected);
  });
});

// ---- 真实编辑器：上报给宿主的改动、撤销 ----

let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const editor = createRef<GujiEditorHandle>();
const onChange = vi.fn();
const onDocChange = vi.fn();
const source = "@1\n\n#𠀤甲乙\n";

async function mount(value: string) {
  await act(async () => root.render(createElement(GujiEditor, {
    ref: editor, value, onChange, onDocChange,
  })));
  return EditorView.findFromDOM(container.querySelector(".cm-content")!)!;
}

beforeEach(async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  onChange.mockReset();
  onDocChange.mockClear();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await mount(source);
});

afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

const reported = () => (onDocChange.mock.calls as unknown as Array<[DocChange[]]>).map(([changes]) => changes);
const reportedChanges = () => reported().flatMap((changes) => changes.map(({ ops, event }) => ({ ops, event })));
// jsdom 里 CodeMirror 按非 Mac 平台算修饰键，Mod-z 即 Ctrl-z
const undo = (view: EditorView) => {
  const event = new KeyboardEvent("keydown", { key: "z", ctrlKey: true, bubbles: true, cancelable: true });
  view.contentDOM.dispatchEvent(event);
  return event.defaultPrevented;
};

describe("真实编辑器", () => {
  it("正文里键入空格：文档与上报的改动都是 *，仍记作键入；撤销还原", async () => {
    const view = EditorView.findFromDOM(container.querySelector(".cm-content")!)!;
    const at = source.indexOf("乙");
    await act(async () => view.dispatch({ selection: { anchor: at } }));
    await act(async () => keyIn(view, " "));
    expect(onChange.mock.lastCall?.[0]).toBe(source.replace("甲乙", "甲*乙"));
    expect(reportedChanges()).toEqual([{ ops: [{ from: at, to: at, insert: "*" }], event: "input.type" }]);
    expect(view.state.selection.main.head).toBe(at + 1);
    await act(async () => { expect(undo(view)).toBe(true); });
    expect(text(view)).toBe(source);
    expect(onChange.mock.lastCall?.[0]).toBe(source);
  });

  it("与前后打的字并成一步撤销", async () => {
    const view = EditorView.findFromDOM(container.querySelector(".cm-content")!)!;
    const at = source.indexOf("乙");
    await act(async () => view.dispatch({ selection: { anchor: at } }));
    await act(async () => keyIn(view, "丙"));
    await act(async () => keyIn(view, " "));
    await act(async () => keyIn(view, "丁"));
    expect(text(view)).toBe(source.replace("乙", "丙*丁乙"));
    await act(async () => { expect(undo(view)).toBe(true); });
    expect(text(view)).toBe(source);
  });

  it("注释里键入空格照原样保留", async () => {
    const value = "@1\n\n#甲//：𠀤\n";
    const view = await mount(value);
    const at = value.indexOf("𠀤");
    await act(async () => view.dispatch({ selection: { anchor: at } }));
    await act(async () => keyIn(view, " "));
    expect(onChange.mock.lastCall?.[0]).toBe(value.replace("//：𠀤", "//： 𠀤"));
    expect(reportedChanges().at(-1)).toEqual({ ops: [{ from: at, to: at, insert: " " }], event: "input.type" });
  });
});
