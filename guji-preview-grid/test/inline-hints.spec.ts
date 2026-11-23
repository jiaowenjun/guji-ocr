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
