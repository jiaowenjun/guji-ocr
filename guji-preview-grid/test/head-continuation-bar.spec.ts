// @vitest-environment jsdom
// 页首续文提示条：真实 DatasetWorkspace 与编辑器（只替换无布局能力的外壳），
// /dataset/page-tool 的 head-continuation 由 fetch 模拟。「补上」经编辑器事务改缓冲——
// 改动带自己的事件名上报，随自动保存记入草稿变动历史；补上后重查，提示自行收起。
import { StrictMode, act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { EditorView } from "@codemirror/view";
import { toast } from "sonner";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DatasetWorkspace } from "../src/components/dataset/DatasetWorkspace";
import type { PageEntry } from "../src/components/dataset/DatasetView";
import type { DocChange } from "../src/components/editor/changes";
import { headContinuationDelays } from "../src/components/dataset/use-head-continuation";
import type { HeadContinuation } from "../src/components/dataset/head-continuation";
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

const P1 = "【唐韻】息流切【集韻】【韻會】【正韻】思留切，𠀤音羞。";
const P2 = "又姓。漢屯騎校尉修炳。";
const MISSING: HeadContinuation = {
  ok: true, page: 468, state: "missing", evidence: "ocr", host: "修", host_page: 467,
  offset: 36, rest_chars: 36, missing: "唐韻息流切集韻韻會正韻思留切", insert_before: [P1, P2], prepend: "",
};
const OK: HeadContinuation = { ok: true, page: 468, state: "ok", host: "修", host_page: 467, rest_chars: 36 };
const draft = "@468\n\n#俯\n【唐韻】匪甫切，音斧。\n";
const done = `@468\n\n${P1}\n\n${P2}\n\n#俯\n【唐韻】匪甫切，音斧。\n`;

describe("页首续文提示条", () => {
  /** fetch 里的 /dataset/page-tool：按本页文本作答——页首已有续文就 ok，否则用脚本给的结果 */
  let answer: (text: string) => HeadContinuation;
  const queries: Array<{ action: string; page: number; text?: string }> = [];
  const entryOf = (page: number): PageEntry => {
    const stem = String(page).padStart(4, "0");
    return { page, image: `${stem}.jpg`, gj: `${stem}.gj`, width: 1130, height: 1707 };
  };
  const onChange = vi.fn();
  const onDocChange = vi.fn();
  let root: Root | null = null;
  let container: HTMLDivElement;
  const props = (text: string | undefined) => ({
    entry: entryOf(468), config: KANGXI_DATASET, text, originalLoaded: true, dirty: false, saveStatus: { state: "saved" },
    cells: false, scanCells: false, blanksOnly: true, editorTheme: "light",
    onChange, onDocChange, onReset: vi.fn(), onFormat: vi.fn(),
  });
  /** 宿主把缓冲送回编辑器（应用里是自动保存记下改动后回灌） */
  const show = (text: string) => act(async () => root!.render(createElement(DatasetWorkspace, props(text))));
  /** 等查询的计时与 fetch 落定 */
  const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 40)); });
  const bar = () => container.querySelector<HTMLElement>("[data-head-continuation]");
  const button = (label: string) => [...container.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent?.trim() === label);
  const reported = () => (onDocChange.mock.calls as unknown as Array<[DocChange[]]>).map(([changes]) => changes);

  async function open(text: string | undefined, strict = false) {
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
    const workspace = createElement(DatasetWorkspace, props(text));
    await act(async () => root!.render(strict ? createElement(StrictMode, null, workspace) : workspace));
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
    headContinuationDelays.open = 0;
    headContinuationDelays.recheck = 0;
    queries.length = 0;
    answer = (text) => (text.includes(P1) ? OK : MISSING);
    vi.stubGlobal("fetch", vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
      if (String(url) !== "/dataset/page-tool") return { ok: false, status: 500, json: async () => ({}) } as Response;
      const body = JSON.parse(String(init?.body)) as { action: string; page: number; text?: string };
      queries.push(body);
      return { ok: true, status: 200, json: async () => (body.text === undefined ? OK : answer(body.text)) } as Response;
    }));
    vi.clearAllMocks();
  });

  afterEach(async () => {
    headContinuationDelays.open = 600;
    headContinuationDelays.recheck = 500;
    if (root) await act(async () => root!.unmount());
    root = null;
    document.body.replaceChildren();
    vi.unstubAllGlobals();
  });

  it("页首缺上一页末字头的续文：提示条说明缺什么；「补上」把原文排到 @页码 行之后，改动记 input.head-continuation；重查后收起", async () => {
    const view = (await open(draft))!;
    await settle();
    expect(queries).toEqual([{ action: "head-continuation", page: 468, text: draft }]);
    expect(bar()?.textContent).toContain("页首缺上一页「修」的续文 36 字");
    expect(bar()?.textContent).toContain("本页原图开头读到了这段字");
    expect(bar()?.getAttribute("data-head-continuation")).toBe("missing");

    await act(async () => button("补上")!.click());
    expect(view.state.doc.toString()).toBe(done);
    // 光标落在插入的文本之后，即本页首字头行的行首
    expect(view.state.selection.main.head).toBe(done.indexOf("#俯"));
    expect(onChange.mock.lastCall?.[0]).toBe(done);
    expect(reported().at(-1)?.[0]).toMatchObject({
      event: "input.head-continuation", ops: [{ from: draft.indexOf("#俯"), to: draft.indexOf("#俯"), insert: `${P1}\n\n${P2}\n\n` }],
    });
    expect(toast.success).toHaveBeenLastCalledWith("@468 已补上页首续文（上一页「修」的续文 36 字）");
    // 编辑器已改、宿主还没回灌：提示还在；回灌后按新缓冲重查，页首已不缺，收起
    await show(done);
    await settle();
    expect(bar()).toBeNull();
    expect(queries.at(-1)?.text).toBe(done);
  });

  it("部分缺：半行接在本页首行行首", async () => {
    answer = () => ({
      ok: true, page: 468, state: "partial", evidence: "none", host: "傳", host_page: 467,
      offset: 7, rest_chars: 40, insert_before: [], prepend: "丁戀反。又",
    });
    const start = "@468\n\n【正韻】授也，續也。\n#俯\n";
    const view = (await open(start))!;
    await settle();
    expect(bar()?.textContent).toContain("页首缺上一页「傳」续文的前 7 字");
    expect(bar()?.textContent).toContain("本页 OCR 没能确认，请对照原图");
    await act(async () => button("补上")!.click());
    expect(view.state.doc.toString()).toBe("@468\n\n丁戀反。又【正韻】授也，續也。\n#俯\n");
  });

  it("原图说这段不在本页页首、或页首不缺：不提示，之后改缓冲也不再查", async () => {
    answer = () => ({ ...MISSING, evidence: "against" });
    await open(draft);
    await settle();
    expect(bar()).toBeNull();
    await show(`${draft}補一句。\n`);
    await settle();
    expect(queries).toHaveLength(1);

    answer = () => OK;
    await act(async () => root!.unmount());
    root = null;
    document.body.replaceChildren();
    await open(done);
    await settle();
    expect(bar()).toBeNull();
    await show(`${done}補一句。\n`);
    await settle();
    expect(queries).toHaveLength(2);
  });

  it("「忽略」：不动文本，本页不再提示", async () => {
    const view = (await open(draft))!;
    await settle();
    await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="忽略页首续文提示"]')!.click());
    expect(view.state.doc.toString()).toBe(draft);
    expect(bar()).toBeNull();
    await show(draft);
    await settle();
    expect(bar()).toBeNull();
  });

  it("提示在时手动补上页首：重查后收起", async () => {
    await open(draft);
    await settle();
    expect(bar()).not.toBeNull();
    await show(done);
    await settle();
    expect(bar()).toBeNull();
  });

  it("页面还没加载时不查；严格模式下 effect 重跑也只查一次", async () => {
    await open(undefined, true);
    expect(queries).toHaveLength(0);
    expect(bar()).toBeNull();
  });

  it("查询失败不提示", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 400, json: async () => ({ ok: false, error: "boom" }) }) as Response));
    await open(draft);
    await settle();
    expect(bar()).toBeNull();
  });
});
