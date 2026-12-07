// @vitest-environment jsdom
// 工具栏「《》→【】」（书名号归一化）：真实 DatasetWorkspace 与编辑器（只替换无布局能力的外壳）。
// 点击经编辑器事务改缓冲——整页成对的书名号一次换完，撤销一次还原；改动带自己的事件名 input.title-marks 上报，
// 随自动保存记入草稿变动历史；渲染图里书名成了框。不成对的不动、提示里报数。换哪几处的判定在 title-marks.spec.ts。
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

describe("工具栏「《》→【】」", () => {
  const source = "@726\n\n#𠡦\n大周泰山𥓓。*【唐史】作𠡦。《說文》𠡦字原刻作𠦚。\n取大周帝業。《正字通》俗𠦚字 //：見《字彙》\n千千萬萬年之意。《集\n韻》音同。\n";
  /** 点一次之后的样子：正文里成对的换了，行内注释里的《字彙》没换 */
  const done = "@726\n\n#𠡦\n大周泰山𥓓。*【唐史】作𠡦。【說文】𠡦字原刻作𠦚。\n取大周帝業。【正字通】俗𠦚字 //：見《字彙》\n千千萬萬年之意。【集\n韻】音同。\n";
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
  /** 检索串里那一个书名号的位置 */
  const markAt = (text: string, needle: string) => at(text, needle) + needle.search(/[《》]/);
  /** 一处改动：把检索串里那一个书名号换成同一种框的另一半 */
  const swap = (text: string, needle: string) => {
    const from = markAt(text, needle);
    return { from, to: from + 1, insert: needle.includes("《") ? "【" : "】" };
  };
  /** 六处改动：本页三对书名号（各处等长，先后无关） */
  const swaps = (text: string) => ["《說", "文》", "《正", "通》", "《集", "韻》"].map((needle) => swap(text, needle));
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
  /** 渲染图上的书名框 */
  const frames = () => container.querySelectorAll(".m-book").length;
  /** 每次 onDocChange 调用里的改动 */
  const reported = () => (onDocChange.mock.calls as unknown as Array<[DocChange[]]>).map(([changes]) => changes);
  const undo = (view: EditorView) => act(async () => view.contentDOM.dispatchEvent(
    new KeyboardEvent("keydown", { key: "z", ctrlKey: true, bubbles: true, cancelable: true }),
  ));

  /** 打开一页：真实编辑器；原图字格识别在卸载前不会发出请求 */
  async function open(page: number, text: string | undefined) {
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
    opened = page;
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

  it("点按钮：成对的书名号换成书名框，注释里的不动；一次改动，光标留在原处，改动记 input.title-marks；渲染图里书名成了框；撤销一步还原", async () => {
    const view = (await open(726, source))!;
    // 换之前只有【唐史】一个框（书名号不印出）
    expect(frames()).toBe(1);
    const cursor = at(source, "說文》");
    await act(async () => view.dispatch({ selection: { anchor: cursor } }));
    onDocChange.mockClear();
    await act(async () => button("《》→【】").click());
    expect(view.state.doc.toString()).toBe(done);
    expect(view.state.selection.main).toMatchObject({ from: cursor, to: cursor, head: cursor });
    expect(done.startsWith("說文", cursor)).toBe(true);
    expect(onChange.mock.lastCall?.[0]).toBe(done);
    expect(reported()).toHaveLength(1);
    expect(reported().at(-1)).toEqual([{ ops: swaps(source), event: "input.title-marks", t: expect.any(Number) }]);
    expect(toast.success).toHaveBeenLastCalledWith("@726 《》→【】 3 处");
    // 草稿变动历史按服务端的规则读：从盘上的文本逐处施行得到改后的全文，记成逐处的 edit
    expect(planHistory({ disk: source, content: done, changes: reported()[0]!, lastHash: textHash(source), now: 1 })).toEqual([
      { v: 1, k: "edit", t: expect.any(Number), event: "input.title-marks", ops: swaps(source), hash: textHash(done) },
    ]);
    // 宿主送回新缓冲：编辑器里字还在，渲染图里多了三个框
    await show(done);
    expect(view.state.doc.toString()).toBe(done);
    expect(frames()).toBe(4);

    await undo(view);
    expect(view.state.doc.toString()).toBe(source);
    expect(reported().at(-1)?.[0].event).toBe("undo");
    await show(source);
    expect(frames()).toBe(1);
    // 撤销之后再点：照样换
    onDocChange.mockClear();
    await act(async () => button("《》→【】").click());
    expect(view.state.doc.toString()).toBe(done);
    expect(reported().at(-1)?.[0].event).toBe("input.title-marks");
  });

  it("不成对的留着：混写【說文》長箋】里的》没换（换了框会裂成两个），提示里报数", async () => {
    const text = "@1797\n\n#惢\n興將何詠。*【說文》長箋】借華心形。《字彙》心部。\n";
    const view = (await open(1797, text))!;
    await act(async () => button("《》→【】").click());
    const kept = text.replace("《字彙》", "【字彙】");
    expect(view.state.doc.toString()).toBe(kept);
    expect(kept).toContain("*【說文》長箋】借華心形。【字彙】");
    expect(reported().at(-1)).toEqual([{ ops: [swap(text, "《字彙》"), swap(text, "彙》")], event: "input.title-marks", t: expect.any(Number) }]);
    expect(toast.success).toHaveBeenLastCalledWith("@1797 《》→【】 1 处；1 个不成对的《》没换");
  });

  it.each([
    ["没有书名号", 726, "@726\n\n#𠡦\n大周泰山𥓓。*【唐史】作𠡦。\n", "@726 没有《》"],
    ["只有不成对的", 2271, "@2271\n\n#𢿮\n【說\n文》\n\n長箋】同亂。\n", "@2271 1 个《》不成对，没换"],
    ["只有注释里有", 726, "@726\n\n#𠡦\n大周泰山𥓓。//：見《字彙》\n", "@726 没有《》"],
  ])("%s：不动文本，只提示", async (_name, page, text, message) => {
    const view = (await open(page, text))!;
    await act(async () => button("《》→【】").click());
    expect(view.state.doc.toString()).toBe(text);
    expect(onDocChange).not.toHaveBeenCalled();
    expect(toast).toHaveBeenLastCalledWith(message);
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("编辑器里还没保存的改动也在内：刚敲进去的一对跟着一起换", async () => {
    const view = (await open(726, source))!;
    const from = at(source, "之意。") + "之意。".length;
    await act(async () => view.dispatch({ changes: { from, insert: "見《玉篇》。" }, selection: { anchor: from + 6 } }));
    const typed = source.replace("之意。", "之意。見《玉篇》。");
    expect(view.state.doc.toString()).toBe(typed);
    onDocChange.mockClear();
    await act(async () => button("《》→【】").click());
    expect(view.state.doc.toString()).toBe(done.replace("之意。", "之意。見【玉篇】。"));
    expect(reported()).toHaveLength(1);
    expect(reported().at(-1)?.[0].ops).toHaveLength(8);
    expect(toast.success).toHaveBeenLastCalledWith("@726 《》→【】 4 处");
  });

  it("按钮紧跟在「注释」后面；页面还没加载时停用", async () => {
    await open(726, source);
    expect(button("《》→【】").title).toContain("书名号归一化");
    expect(button("格式化并初校").nextElementSibling).toBe(button("注释"));
    expect(button("注释").nextElementSibling).toBe(button("《》→【】"));
    await act(async () => root!.render(createElement(DatasetWorkspace, props(undefined))));
    expect(button("《》→【】").disabled).toBe(true);
  });
});
