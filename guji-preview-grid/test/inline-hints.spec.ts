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
const certain: InlineHint = { pos: source.indexOf("又"), title: "原图此格为空，点击补上", insert: "*" };
const uncertain: InlineHint = { pos: source.lastIndexOf("乙"), title: "落点不确定，点击定位" };
let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const editor = createRef<GujiEditorHandle>();
const onChange = vi.fn();

const mount = (hints?: readonly InlineHint[]) => act(async () => root.render(createElement(GujiEditor, {
  ref: editor, value: source, onChange, hints,
})));
const marks = () => [...container.querySelectorAll<HTMLElement>(".cm-guji-hint")];
const view = () => EditorView.findFromDOM(container.querySelector(".cm-content")!)!;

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
  it("在每个提示位置画一个标记：可补的实心、不确定的浅色，悬停说明照搬", async () => {
    await mount([certain, uncertain]);
    expect(marks().map((mark) => mark.dataset.pos)).toEqual([String(certain.pos), String(uncertain.pos)]);
    expect(marks().map((mark) => mark.classList.contains("cm-guji-hint-uncertain"))).toEqual([false, true]);
    expect(marks().map((mark) => mark.title)).toEqual([certain.title, uncertain.title]);
    // 标记不占文档：文字原样
    expect(view().state.doc.toString()).toBe(source);
  });

  it("没有提示时没有标记；换了一批后标记跟着换", async () => {
    await mount();
    expect(marks()).toEqual([]);
    await mount([certain]);
    expect(marks().map((mark) => mark.dataset.pos)).toEqual([String(certain.pos)]);
    await mount([]);
    expect(marks()).toEqual([]);
  });

  it("点确定的标记：在该处插入文本、光标落到插入文本之后", async () => {
    await mount([certain, uncertain]);
    await act(async () => {
      marks()[0].dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }));
    });
    const expected = source.replace("又", "*又");
    expect(view().state.doc.toString()).toBe(expected);
    expect(onChange.mock.lastCall?.[0]).toBe(expected);
    expect(view().state.selection.main.head).toBe(certain.pos + 1);
  });

  it("点不确定的标记：只把光标移过去，不改文档", async () => {
    await mount([certain, uncertain]);
    await act(async () => {
      marks()[1].dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }));
    });
    expect(view().state.doc.toString()).toBe(source);
    expect(onChange).not.toHaveBeenCalled();
    expect(view().state.selection.main.head).toBe(uncertain.pos);
  });

  it("文档改动后，旧标记先跟着位置走，直到新的一批到达", async () => {
    await mount([certain]);
    await act(async () => view().dispatch({ changes: { from: 0, insert: "x" } }));
    expect(marks().map((mark) => mark.dataset.pos)).toEqual([String(certain.pos + 1)]);
    const moved = { ...certain, pos: certain.pos + 1 };
    await mount([moved]);
    expect(marks().map((mark) => mark.dataset.pos)).toEqual([String(certain.pos + 1)]);
  });

  it("同一位置有多个提示时只画一个标记，能插入的优先", async () => {
    await mount([uncertain, { ...certain, pos: uncertain.pos }]);
    expect(marks()).toHaveLength(1);
    expect(marks()[0].classList.contains("cm-guji-hint-uncertain")).toBe(false);
  });

  it("insertText：在指定位置插入并把光标放到其后，位置按当前文档截取", async () => {
    await mount();
    await act(async () => editor.current!.insertText(certain.pos, "*"));
    expect(onChange.mock.lastCall?.[0]).toBe(source.replace("又", "*又"));
    expect(view().state.selection.main.head).toBe(certain.pos + 1);
    await act(async () => editor.current!.insertText(10_000, "*"));
    expect(view().state.doc.toString()).toBe(source.replace("又", "*又") + "*");
  });
});
