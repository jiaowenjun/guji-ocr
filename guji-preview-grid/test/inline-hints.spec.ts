// @vitest-environment jsdom
import { act, createElement, createRef } from "react";
import { createRoot } from "react-dom/client";
import { EditorView } from "@codemirror/view";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GujiEditor, type GujiEditorHandle } from "../src/components/editor/GujiEditor";
import type { InlineHint } from "../src/components/editor/inline-hints";

Object.defineProperties(Range.prototype, {
  getClientRects: { configurable: true, value: () => [] },
  getBoundingClientRect: { configurable: true, value: () => new DOMRect() },
});

const source = "@1\n\n#甲\n乙乙又乙乙\n";
const certain: InlineHint = { id: "a", pos: source.indexOf("又"), title: "原图此格为空—— 左键补上，右键删除提示", insert: "*" };
// 落点不确定但可以补：补在候选区间的开头
const guess: InlineHint = { id: "b", pos: source.lastIndexOf("乙"), title: "落点在此区间内不能确定—— 左键补在区间开头，右键删除提示", insert: "*", uncertain: true };
// 没有可补的内容：左键只定位
const locate: InlineHint = { id: "c", pos: source.lastIndexOf("乙"), title: "只定位" };
let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const editor = createRef<GujiEditorHandle>();
const onChange = vi.fn();

const mount = (hints?: readonly InlineHint[], onDismissHint?: (hint: InlineHint) => void) => act(async () => root.render(createElement(GujiEditor, {
  ref: editor, value: source, onChange, hints, onDismissHint,
})));
const marks = () => [...container.querySelectorAll<HTMLElement>(".cm-guji-hint")];
const view = () => EditorView.findFromDOM(container.querySelector(".cm-content")!)!;
const mouse = (type: string, init: MouseEventInit = {}) => new MouseEvent(type, { bubbles: true, cancelable: true, ...init });
const doc = () => view().state.doc.toString();

beforeEach(async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  onChange.mockReset();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
  vi.unstubAllGlobals();
});

describe("编辑器行内提示", () => {
  it("在每个提示位置画一个标记：落点确定的实心、不确定的浅色 *?，悬停说明照搬", async () => {
    await mount([certain, guess]);
    expect(marks().map((mark) => mark.dataset.pos)).toEqual([String(certain.pos), String(guess.pos)]);
    expect(marks().map((mark) => mark.classList.contains("cm-guji-hint-uncertain"))).toEqual([false, true]);
    expect(marks().map((mark) => mark.textContent)).toEqual(["*", "*?"]);
    expect(marks().map((mark) => mark.title)).toEqual([certain.title, guess.title]);
    // 标记不占文档：文字原样
    expect(doc()).toBe(source);
  });

  it("没有提示时没有标记；换了一批后标记跟着换", async () => {
    await mount();
    expect(marks()).toEqual([]);
    await mount([certain]);
    expect(marks().map((mark) => mark.dataset.pos)).toEqual([String(certain.pos)]);
    await mount([]);
    expect(marks()).toEqual([]);
  });

  it("左键点标记：在该处插入文本、光标落到插入文本之后", async () => {
    await mount([certain, guess]);
    await act(async () => marks()[0].dispatchEvent(mouse("mousedown", { button: 0 })));
    const expected = source.replace("又", "*又");
    expect(doc()).toBe(expected);
    expect(onChange.mock.lastCall?.[0]).toBe(expected);
    expect(view().state.selection.main.head).toBe(certain.pos + 1);
  });

  it("落点不确定的标记：左键同样补上", async () => {
    await mount([certain, guess]);
    await act(async () => marks()[1].dispatchEvent(mouse("mousedown", { button: 0 })));
    expect(doc()).toBe(`${source.slice(0, guess.pos)}*${source.slice(guess.pos)}`);
    expect(view().state.selection.main.head).toBe(guess.pos + 1);
  });

  it("没有可补内容的标记：左键只把光标移过去，不改文档", async () => {
    await mount([locate]);
    await act(async () => marks()[0].dispatchEvent(mouse("mousedown", { button: 0 })));
    expect(doc()).toBe(source);
    expect(onChange).not.toHaveBeenCalled();
    expect(view().state.selection.main.head).toBe(locate.pos);
  });

  it("圈注预览：标记是补上去的源码 #(标签)，多一圈 cm-guji-hint-ring；左键补上，光标落在末尾；右键同样交还删除", async () => {
    const ring: InlineHint = { id: "ring:0:1:1", pos: source.indexOf("#甲"), title: "原图圈注「九」—— 转写未录，左键在字头前补 #(九)，右键删除提示", insert: "#(九)", ring: true };
    const unsure: InlineHint = { ...ring, id: "ring:0:2:2", pos: source.lastIndexOf("乙"), insert: "#()", ring: true, uncertain: true };
    const onDismissHint = vi.fn();
    await mount([ring, unsure], onDismissHint);
    const [a, b] = marks();
    expect([a.className, b.className]).toEqual(["cm-guji-hint cm-guji-hint-ring", "cm-guji-hint cm-guji-hint-ring cm-guji-hint-uncertain"]);
    expect([a.textContent, b.textContent]).toEqual(["#(九)", "#()"]);
    expect(a.title).toBe(ring.title);
    expect(doc()).toBe(source);
    await act(async () => a.dispatchEvent(mouse("mousedown", { button: 0 })));
    expect(doc()).toBe(`${source.slice(0, ring.pos)}#(九)${source.slice(ring.pos)}`);
    expect(onChange.mock.lastCall?.[0]).toBe(doc());
    expect(view().state.selection.main.head).toBe(ring.pos + "#(九)".length);
    // 右键：与 * 的标记一样交还外部删除（文档改动后它的位置跟着往后挪了）
    await act(async () => marks()[1].dispatchEvent(mouse("contextmenu", { button: 2 })));
    expect(onDismissHint.mock.calls).toEqual([[{ ...unsure, pos: unsure.pos + "#(九)".length }]]);
  });

  it("补的是空的 #()：左键补上后光标放进括号里", async () => {
    const hole: InlineHint = { id: "ring:0:3:3", pos: source.indexOf("#甲"), title: "标签读不出—— 左键补上空的 #()", insert: "#()", ring: true, caret: 2 };
    await mount([hole]);
    await act(async () => marks()[0].dispatchEvent(mouse("mousedown", { button: 0 })));
    expect(doc()).toBe(`${source.slice(0, hole.pos)}#()${source.slice(hole.pos)}`);
    expect(view().state.selection.main.head).toBe(hole.pos + 2);
  });

  it("接在页尾另起一行的：标记前面带 ↵，补上的文本带换行", async () => {
    const tail: InlineHint = { id: "ring:0:9:9", pos: source.length, title: "圈在页尾，字头在下一页", insert: "\n#(十二)\n", ring: true };
    await mount([tail]);
    expect(marks()[0].textContent).toBe("↵#(十二)");
    await act(async () => marks()[0].dispatchEvent(mouse("mousedown", { button: 0 })));
    expect(doc()).toBe(`${source}\n#(十二)\n`);
    expect(view().state.selection.main.head).toBe(source.length + "\n#(十二)\n".length);
  });

  it("文档改动后，旧标记先跟着位置走，直到新的一批到达", async () => {
    await mount([certain]);
    await act(async () => view().dispatch({ changes: { from: 0, insert: "x" } }));
    expect(marks().map((mark) => mark.dataset.pos)).toEqual([String(certain.pos + 1)]);
    const moved = { ...certain, pos: certain.pos + 1 };
    await mount([moved]);
    expect(marks().map((mark) => mark.dataset.pos)).toEqual([String(certain.pos + 1)]);
  });

  it("同一位置有多个提示时只画一个标记，落点确定的优先", async () => {
    await mount([guess, { ...certain, pos: guess.pos }]);
    expect(marks()).toHaveLength(1);
    expect(marks()[0].classList.contains("cm-guji-hint-uncertain")).toBe(false);
  });

  it("右键点标记：把提示交还 onDismissHint，不改文档，并拦下系统菜单", async () => {
    const onDismissHint = vi.fn();
    await mount([certain], onDismissHint);
    await act(async () => {
      const mark = marks()[0];
      mark.dispatchEvent(mouse("mousedown", { button: 2 })); // 右键的按下不是点击
      mark.dispatchEvent(mouse("mouseup", { button: 2 }));
      expect(mark.dispatchEvent(mouse("contextmenu", { button: 2 }))).toBe(false);
    });
    expect(doc()).toBe(source);
    expect(onChange).not.toHaveBeenCalled();
    expect(onDismissHint.mock.calls).toEqual([[certain]]);
  });

  it("同一位置叠着几个提示时，右键把它们一起交还", async () => {
    const onDismissHint = vi.fn();
    const solid = { ...certain, pos: guess.pos };
    await mount([guess, solid], onDismissHint);
    expect(marks()).toHaveLength(1);
    await act(async () => marks()[0].dispatchEvent(mouse("contextmenu", { button: 2 })));
    expect(onDismissHint.mock.calls).toEqual([[guess], [solid]]);
  });

  it("mac 上 Ctrl-点按等同右键：按下不插入，由随后的 contextmenu 处理", async () => {
    const onDismissHint = vi.fn();
    await mount([certain], onDismissHint);
    await act(async () => marks()[0].dispatchEvent(mouse("mousedown", { button: 0, ctrlKey: true })));
    expect(doc()).toBe(source);
    expect(onChange).not.toHaveBeenCalled();
    await act(async () => expect(marks()[0].dispatchEvent(mouse("contextmenu", { button: 0, ctrlKey: true }))).toBe(false));
    expect(onDismissHint.mock.calls).toEqual([[certain]]);
  });

  it("没有右键回调时：右键照常交给系统菜单，也不改文档", async () => {
    await mount([certain]);
    await act(async () => expect(marks()[0].dispatchEvent(mouse("contextmenu", { button: 2 }))).toBe(true));
    expect(doc()).toBe(source);
  });

  it("insertText：在指定位置插入并把光标放到其后，位置按当前文档截取", async () => {
    await mount();
    await act(async () => editor.current!.insertText(certain.pos, "*"));
    expect(onChange.mock.lastCall?.[0]).toBe(source.replace("又", "*又"));
    expect(view().state.selection.main.head).toBe(certain.pos + 1);
    await act(async () => editor.current!.insertText(10_000, "*"));
    expect(doc()).toBe(source.replace("又", "*又") + "*");
  });
});
