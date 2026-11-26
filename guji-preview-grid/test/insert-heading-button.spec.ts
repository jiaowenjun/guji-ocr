// @vitest-environment jsdom
// 工具栏「插入标题行」：真实 DatasetWorkspace 与编辑器（只替换无布局能力的外壳）。
// 按钮只在真能插时出现；点击经编辑器事务改缓冲——撤销是一步，改动带自己的事件名上报，
// 随自动保存记入草稿变动历史。判定本身与语料回放在 insert-heading.spec.ts。
import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { EditorView } from "@codemirror/view";
import { toast } from "sonner";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DatasetWorkspace } from "../src/components/dataset/DatasetWorkspace";
import type { PageEntry } from "../src/components/dataset/DatasetView";
import type { DocChange } from "../src/components/editor/changes";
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

describe("工具栏「插入标题行」", () => {
  /** 打开一页用的清单项；原图字格识别在测试里不成功，尺寸只是摆设 */
  const entryOf = (page: number): PageEntry => {
    const stem = String(page).padStart(4, "0");
    return { page, image: `${stem}.jpg`, gj: `${stem}.gj`, width: 1130, height: 1707 };
  };
  const onChange = vi.fn();
  const onDocChange = vi.fn();
  let root: Root | null = null;
  let container: HTMLDivElement;
  let opened: number;
  const props = (text: string | undefined) => ({
    entry: entryOf(opened), config: KANGXI_DATASET, text, originalLoaded: true, dirty: false, saveStatus: { state: "saved" },
    cells: false, scanCells: false, blanksOnly: true, editorTheme: "light",
    onChange, onDocChange, onReset: vi.fn(), onFormat: vi.fn(),
  });
  /** 宿主把缓冲送回编辑器（应用里是自动保存记下改动后回灌）：下一次点击按新文本判定 */
  const show = (text: string) => act(async () => root!.render(createElement(DatasetWorkspace, props(text))));
  const button = (label: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === label)!;
  /** 每次 onDocChange 调用里的改动 */
  const reported = () => (onDocChange.mock.calls as unknown as Array<[DocChange[]]>).map(([changes]) => changes);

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

  it("页首第一个字头是部首：点按钮插入标题行，改动记 input.heading；插完按钮消失，撤销后回来", async () => {
    const draft = "@694\n\n#勹\n裹也。\n";
    const done = "@694\n\n#**勹部$\n\n#勹\n裹也。\n";
    const view = (await open(694, draft))!;
    await act(async () => button("插入标题行").click());
    expect(view.state.doc.toString()).toBe(done);
    // 光标落在插入的文本之后，即字头行行首
    expect(view.state.selection.main.head).toBe(done.indexOf("#勹"));
    expect(onChange.mock.lastCall?.[0]).toBe(done);
    expect(reported().at(-1)?.[0]).toMatchObject({
      event: "input.heading", ops: [{ from: draft.indexOf("#勹"), to: draft.indexOf("#勹"), insert: "#**勹部$\n\n" }],
    });
    expect(toast.success).toHaveBeenLastCalledWith("@694 已插入标题行 #**勹部$");
    // 宿主送回新缓冲后已有标题行：按钮不再出现，也就不会再插一次
    await show(done);
    expect(button("插入标题行")).toBeUndefined();

    await act(async () => view.contentDOM.dispatchEvent(
      new KeyboardEvent("keydown", { key: "z", ctrlKey: true, bubbles: true, cancelable: true }),
    ));
    expect(view.state.doc.toString()).toBe(draft);
    expect(reported().at(-1)?.[0].event).toBe("undo");
    await show(draft);
    expect(button("插入标题行")).toBeDefined();
    await act(async () => button("插入标题行").click());
    expect(view.state.doc.toString()).toBe(done);
  });

  it.each([
    ["页首第一个字头不是部首", "@695\n\n#勽\n【集韻】力救切\n"],
    ["页首是上一页词条的续文", "@695\n\n雜天下之川。*【玉篇】今作\n鳩。\n\n#勽\n"],
    ["没有字头", "@397\n"],
    ["已有标题行", "@330\n\n#**丨部$\n\n#丨\n"],
    ["标题行后面带着注", "@398\n\n#康熙字典$\n\n#*子集中*二画$\n\n#**人部*⺅同$\n"],
  ])("%s时不显示按钮，工具栏其余按钮照旧", async (_name, text) => {
    await open(694, text);
    expect(button("插入标题行")).toBeUndefined();
    for (const label of ["格式化", "重置", "Vim 模式"]) expect(button(label), label).toBeDefined();
  });

  it("页面还没加载时不显示按钮", async () => {
    await open(694, undefined);
    expect(button("插入标题行")).toBeUndefined();
  });

  it("按钮跟着文本走：页首字头改成部首才出现", async () => {
    await open(694, "@694\n\n#勽\n【集韻】力救切\n");
    expect(button("插入标题行")).toBeUndefined();
    await show("@694\n\n#勹\n裹也。\n");
    expect(button("插入标题行")).toBeDefined();
  });
});
