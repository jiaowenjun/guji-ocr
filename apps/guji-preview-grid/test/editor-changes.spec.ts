// @vitest-environment jsdom
// 编辑器把每一步改动的逐处细节报给宿主（自动保存据此记草稿变动历史）。
import { act, createElement, createRef } from "react";
import { createRoot } from "react-dom/client";
import { EditorView } from "@codemirror/view";
import { Transaction } from "@codemirror/state";
import { ExternalChange } from "@uiw/react-codemirror";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GujiEditor, type GujiEditorHandle } from "../src/components/editor/GujiEditor";
import { changesOf, type DocChange } from "../src/components/editor/changes";
import { applyOps } from "../scripts/dataset-save-plugin";
import type { InlineHint } from "../src/components/editor/inline-hints";

Object.defineProperties(Range.prototype, {
  getClientRects: { configurable: true, value: () => [] },
  getBoundingClientRect: { configurable: true, value: () => new DOMRect() },
});

const source = "@1\n\n#𠀤甲乙\n";
let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const editor = createRef<GujiEditorHandle>();
const onChange = vi.fn();
const onDocChange = vi.fn();
const at = (glyph: string) => source.indexOf(glyph);

async function mount(value: string, extra: { hints?: readonly InlineHint[] } = {}) {
  await act(async () => root.render(createElement(GujiEditor, {
    ref: editor, value, onChange, onDocChange, ...extra,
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

/** 每次 onDocChange 调用里的第一条改动 */
const reported = () => (onDocChange.mock.calls as unknown as Array<[DocChange[]]>).map(([changes]) => changes);

describe("编辑器上报逐处改动", () => {
  it("一步改动报一次：位置、改后文本和引发它的事件；只动光标不报", async () => {
    const view = EditorView.findFromDOM(container.querySelector(".cm-content")!)!;
    await act(async () => view.dispatch({
      changes: { from: at("乙"), to: at("乙") + 1, insert: "丙" },
      annotations: Transaction.userEvent.of("input.type"),
    }));
    expect(onChange.mock.lastCall?.[0]).toBe(source.replace("乙", "丙"));
    expect(reported()).toHaveLength(1);
    expect(reported()[0][0]).toMatchObject({ ops: [{ from: at("乙"), to: at("乙") + 1, insert: "丙" }], event: "input.type" });
    expect(reported()[0][0].t).toBeGreaterThan(0);

    await act(async () => view.dispatch({ selection: { anchor: 0 } }));
    expect(reported()).toHaveLength(1);
  });

  it("没有事件名的改动（自定义键位、vim 的一部分）记 null；一个事务里的多处改动合成一条，位置按顺序施行", async () => {
    const view = EditorView.findFromDOM(container.querySelector(".cm-content")!)!;
    await act(async () => view.dispatch({
      changes: [{ from: at("甲"), insert: "*" }, { from: at("乙"), to: at("乙") + 1, insert: "丙" }],
    }));
    expect(reported()).toHaveLength(1);
    expect(reported()[0][0]).toMatchObject({ event: null });
    // 编辑器给出的第二处位置相对改动前的全文；报上去时已经计入第一处插进来的一个字
    expect(reported()[0][0].ops).toEqual([
      { from: at("甲"), to: at("甲"), insert: "*" }, { from: at("乙") + 1, to: at("乙") + 2, insert: "丙" },
    ]);
    const changed = source.replace("甲", "*甲").replace("乙", "丙");
    expect(onChange.mock.lastCall?.[0]).toBe(changed);
    // 按顺序施行能从改前的全文得到改后的全文——草稿变动历史正是这样读的，对不上就只能记成整篇改写
    expect(applyOps(source, reported()[0][0].ops)).toBe(changed);
    // 撤销是一步带事件名的改动，同样施行得回去
    await act(async () => view.contentDOM.dispatchEvent(
      new KeyboardEvent("keydown", { key: "z", ctrlKey: true, bubbles: true, cancelable: true }),
    ));
    expect(onChange.mock.lastCall?.[0]).toBe(source);
    expect(reported().at(-1)?.[0].event).toBe("undo");
    expect(applyOps(changed, reported().at(-1)![0].ops)).toBe(source);
  });

  it("宿主经 value 换入新全文（翻页、格式化）不是编辑器里的改动：不报", async () => {
    await mount("@2\n\n#丁戊\n");
    expect(reported()).toEqual([]);
    expect(onChange).not.toHaveBeenCalled();
  });

  it("点提示补字（编辑器命令与行内标记）记 input.hint，与键入区分", async () => {
    await act(async () => editor.current!.insertText(at("甲"), "*"));
    expect(reported().at(-1)?.[0]).toMatchObject({ event: "input.hint", ops: [{ from: at("甲"), to: at("甲"), insert: "*" }] });

    await mount(source, { hints: [{ pos: at("乙"), title: "原图此格为空", insert: "*" }] });
    onDocChange.mockClear();
    const mark = container.querySelector<HTMLElement>(".cm-guji-hint")!;
    expect(mark.textContent).toBe("*");
    await act(async () => {
      mark.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }));
    });
    expect(reported()).toHaveLength(1);
    expect(reported()[0][0]).toMatchObject({ event: "input.hint", ops: [{ from: at("乙"), to: at("乙"), insert: "*" }] });
  });
});

describe("changesOf", () => {
  it("宿主覆写全文的标记（ExternalChange）不算改动，其余按事务各记一条", () => {
    const seen: Transaction[][] = [];
    const view = new EditorView({
      doc: "abc", parent: document.body,
      extensions: [EditorView.updateListener.of((vu) => { if (vu.docChanged) seen.push(vu.transactions); })],
    });
    view.dispatch({ changes: { from: 0, to: 1, insert: "x" } });
    view.dispatch({ changes: { from: 0, to: 3, insert: "yzw" }, annotations: ExternalChange.of(true) });
    view.dispatch({
      changes: { from: 0, to: 0, insert: "q" },
      annotations: [Transaction.userEvent.of("delete.selection"), ExternalChange.of(false)],
    });
    expect(seen).toHaveLength(3);
    const changes = changesOf(seen.flat());
    expect(changes.map((c) => [c.event, c.ops])).toEqual([
      [null, [{ from: 0, to: 1, insert: "x" }]],
      ["delete.selection", [{ from: 0, to: 0, insert: "q" }]],
    ]);
    view.destroy();
  });
});
