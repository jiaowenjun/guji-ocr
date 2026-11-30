// @vitest-environment jsdom
// 工具栏「注释」：真实 DatasetWorkspace 与编辑器（只替换无布局能力的外壳）。
// 点击经编辑器事务改缓冲——多行也是一步，撤销一次还原；改动带自己的事件名 input.comment 上报，
// 随自动保存记入草稿变动历史；渲染图里不再有被注释的字。往哪里插的判定在 comment-out.spec.ts。
import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { EditorView } from "@codemirror/view";
import { toast } from "sonner";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DatasetWorkspace } from "../src/components/dataset/DatasetWorkspace";
import type { PageEntry } from "../src/components/dataset/DatasetView";
import type { DocChange } from "../src/components/editor/changes";
import { planHistory, textHash } from "../scripts/dataset-save-plugin";
import { KANGXI_DATASET } from "../src/datasets/kangxi";

vi.mock("sonner", () => {
  const toast = Object.assign(vi.fn(), { success: vi.fn(), message: vi.fn(), error: vi.fn(), warning: vi.fn(), loading: vi.fn(), dismiss: vi.fn() });
  return { toast };
});
vi.mock("../src/components/ui/resizable", () => {
  const panel = ({ children }: { children: ReactNode }) => createElement("div", null, children);
  return { ResizablePanelGroup: panel, ResizablePanel: panel, ResizableHandle: () => null };
});
Object.defineProperties(Range.prototype, {
  getClientRects: { configurable: true, value: () => [] },
  getBoundingClientRect: { configurable: true, value: () => new DOMRect() },
});

describe("工具栏「注释」", () => {
  const source = "@726\n\n#𠡦\n大周泰山𥓓。*【唐史】作𠡦。𠡦字原刻作𠦚。\n取大周帝業。\n千千萬萬年之意。\n";
  /** 打开一页用的清单项；原图字格识别在测试里不成功，尺寸只是摆设 */
  const entryOf = (page: number): PageEntry => {
    const stem = String(page).padStart(4, "0");
    return { page, image: `${stem}.jpg`, gj: `${stem}.gj`, width: 1130, height: 1707 };
  };
  const at = (text: string, needle: string) => {
    const i = text.indexOf(needle);
    if (i < 0) throw new Error(`找不到 ${needle}`);
    return i;
  };
  const lineStart = (text: string, needle: string) => at(text, `\n${needle}`) + 1;
  const onChange = vi.fn();
  const onDocChange = vi.fn();
  let root: Root | null = null;
  let container: HTMLDivElement;
  let opened: number;
  const props = (text: string | undefined) => ({
    entry: entryOf(opened), config: KANGXI_DATASET, text, originalLoaded: true, dirty: false, saveStatus: { state: "saved" },
    cells: false, editorTheme: "light",
    onChange, onDocChange, onReset: vi.fn(), onFormat: vi.fn(), onAdvance: vi.fn(), busy: false,
  });
  /** 宿主把缓冲送回编辑器（应用里是自动保存记下改动后回灌）：渲染图跟着换 */
  const show = (text: string) => act(async () => root!.render(createElement(DatasetWorkspace, props(text))));
  const button = (label: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === label)!;
  /** 渲染图上的字（小字格与大字） */
  const rendered = () => [...container.querySelectorAll(".m-cell, .m-large")].map((el) => el.textContent ?? "").join("");
  /** 每次 onDocChange 调用里的改动 */
  const reported = () => (onDocChange.mock.calls as unknown as Array<[DocChange[]]>).map(([changes]) => changes);
  const op = (from: number) => ({ from, to: from, insert: "//：" });
  const undo = (view: EditorView) => act(async () => view.contentDOM.dispatchEvent(
    new KeyboardEvent("keydown", { key: "z", ctrlKey: true, bubbles: true, cancelable: true }),
  ));

  /** 打开一页：真实编辑器；原图字格识别在卸载前不会发出请求 */
  async function open(text: string | undefined) {
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
    opened = 726;
    await act(async () => root!.render(createElement(DatasetWorkspace, props(text))));
    const content = container.querySelector(".cm-content");
    return content ? EditorView.findFromDOM(content)! : null;
  }

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.stubGlobal("ResizeObserver", class {
      observe() {}
      unobserve() {}
      disconnect() {}
    });
    vi.clearAllMocks();
  });

  afterEach(async () => {
    if (root) await act(async () => root!.unmount());
    root = null;
    document.body.replaceChildren();
    vi.unstubAllGlobals();
  });

  it("光标在行中间：光标到行尾成了注释，光标留在原处；渲染图里那几个字不见了；改动记 input.comment；撤销一步还原", async () => {
    const view = (await open(source))!;
    expect(rendered()).toContain("𠡦字原刻");
    const cursor = at(source, "𠡦字原刻");
    await act(async () => view.dispatch({ selection: { anchor: cursor } }));
    onDocChange.mockClear();
    await act(async () => button("注释").click());
    const done = source.replace("作𠡦。𠡦字原刻", "作𠡦。//：𠡦字原刻");
    expect(view.state.doc.toString()).toBe(done);
    expect(view.state.selection.main).toMatchObject({ from: cursor, to: cursor, head: cursor });
    expect(onChange.mock.lastCall?.[0]).toBe(done);
    expect(reported().at(-1)).toEqual([{ ops: [op(cursor)], event: "input.comment", t: expect.any(Number) }]);
    expect(toast).not.toHaveBeenCalled(); // 一次普通的编辑，不出通知
    // 宿主送回新缓冲：编辑器里字还在，渲染图里没有了
    await show(done);
    expect(view.state.doc.toString()).toBe(done);
    expect(rendered()).not.toContain("𠡦字原刻");
    expect(rendered()).toContain("取大周帝業");

    await undo(view);
    expect(view.state.doc.toString()).toBe(source);
    expect(reported().at(-1)?.[0].event).toBe("undo");
  });

  it("选区跨三行：首行从选区起点注到行尾，后面两行行首各加注释符；一次改动，光标落在选区末尾；撤销一次全还原", async () => {
    const view = (await open(source))!;
    const [a, b] = [at(source, "【唐史】"), at(source, "萬年")];
    const [s4, s6] = [lineStart(source, "取大周帝業"), lineStart(source, "千千萬萬")];
    await act(async () => view.dispatch({ selection: { anchor: a, head: b } }));
    onDocChange.mockClear();
    await act(async () => button("注释").click());
    const done = source.replace("*【唐史】", "*//：【唐史】").replace("\n取大周帝業。", "\n//：取大周帝業。").replace("\n千千萬萬", "\n//：千千萬萬");
    expect(view.state.doc.toString()).toBe(done);
    // 光标落在改后文本里原选区末尾的地方：三个注释符都在它前面
    expect(view.state.selection.main).toMatchObject({ from: b + 9, to: b + 9, head: b + 9 });
    expect(at(done, "萬年")).toBe(b + 9);
    // 三处插在同一次改动里；位置按顺序施行（第二、三处已经计入前面插进去的注释符）
    const marked = (from: number) => ({ from, to: from, insert: "//：" });
    expect(reported()).toHaveLength(1);
    expect(reported()[0]).toEqual([{ ops: [marked(a), marked(s4 + 3), marked(s6 + 6)], event: "input.comment", t: expect.any(Number) }]);
    // 草稿变动历史按服务端的规则读：从盘上的文本一步步施行得到改后的全文，才记成逐处的 edit；对不上就退化成整篇的 unverified
    expect(planHistory({ disk: source, content: done, changes: reported()[0], lastHash: textHash(source), now: 1 })).toEqual([
      { v: 1, k: "edit", t: expect.any(Number), event: "input.comment", ops: [marked(a), marked(s4 + 3), marked(s6 + 6)], hash: textHash(done) },
    ]);
    await show(done);
    expect(rendered()).not.toContain("唐史】作");
    expect(rendered()).not.toContain("取大周帝業");
    expect(rendered()).not.toContain("萬年");

    await undo(view);
    expect(view.state.doc.toString()).toBe(source);
    // 撤销也施行得回去
    const undone = planHistory({ disk: done, content: source, changes: reported().at(-1), lastHash: textHash(done), now: 2 });
    expect(undone).toEqual([{ v: 1, k: "edit", t: expect.any(Number), event: "undo", ops: expect.any(Array), hash: textHash(source) }]);
  });

  it("选区末尾落在行首：那一行一个字也没选中，不注释", async () => {
    const view = (await open(source))!;
    const [a, s6] = [at(source, "【唐史】"), lineStart(source, "千千萬萬")];
    const s4 = lineStart(source, "取大周帝業");
    await act(async () => view.dispatch({ selection: { anchor: a, head: s6 } }));
    await act(async () => button("注释").click());
    const done = source.replace("*【唐史】", "*//：【唐史】").replace("\n取大周帝業。", "\n//：取大周帝業。");
    expect(view.state.doc.toString()).toBe(done);
    expect(view.state.selection.main.head).toBe(s6 + 6);
    expect(done.startsWith("千千萬萬", s6 + 6)).toBe(true);
    // 报上去的位置按顺序施行：第二处已经计入首行插进去的注释符
    expect(reported().at(-1)?.[0].ops).toEqual([op(a), op(s4 + 3)]);
  });

  it("选区里的空行和已经是注释的行不加；连着再注释下一段也行", async () => {
    const text = "@726\n\n#甲\n甲乙。\n丙丁。\n\n// 备注\n戊己。\n";
    const view = (await open(text))!;
    const [a, b] = [at(text, "乙"), at(text, "己")];
    const s4 = lineStart(text, "丙丁"), s7 = lineStart(text, "戊己");
    await act(async () => view.dispatch({ selection: { anchor: b, head: a } })); // 倒着选也一样
    await act(async () => button("注释").click());
    expect(view.state.doc.toString()).toBe("@726\n\n#甲\n甲//：乙。\n//：丙丁。\n\n// 备注\n//：戊己。\n");
    expect(reported().at(-1)?.[0].ops).toEqual([op(a), op(s4 + 3), op(s7 + 6)]);
    expect(view.state.selection.main.head).toBe(b + 9);
    // 再把字头注掉：按新文本的位置
    const head = at(text, "#甲") + 1;
    await act(async () => view.dispatch({ selection: { anchor: head } }));
    await act(async () => button("注释").click());
    expect(view.state.doc.toString()).toBe("@726\n\n#//：甲\n甲//：乙。\n//：丙丁。\n\n// 备注\n//：戊己。\n");
    await undo(view);
    expect(view.state.doc.toString()).toBe("@726\n\n#甲\n甲//：乙。\n//：丙丁。\n\n// 备注\n//：戊己。\n");
  });

  it("光标到行尾已经是注释：不动文本，只提示", async () => {
    const text = "@726\n\n#甲\n甲乙。\n// 页尾待核：OCR 余文\n";
    const view = (await open(text))!;
    await act(async () => view.dispatch({ selection: { anchor: at(text, "OCR") } }));
    await act(async () => button("注释").click());
    expect(view.state.doc.toString()).toBe(text);
    expect(onDocChange).not.toHaveBeenCalled();
    expect(toast).toHaveBeenLastCalledWith("@726 光标到行尾已经是注释");
  });

  it("按钮紧跟在「格式化并初校」后面；页面还没加载时停用", async () => {
    await open(source);
    expect(button("注释").title).toContain("有选区时从选区起点注到首行行尾");
    expect(button("格式化并初校").nextElementSibling).toBe(button("注释"));
    await act(async () => root!.render(createElement(DatasetWorkspace, props(undefined))));
    expect(button("注释").disabled).toBe(true);
  });
});
