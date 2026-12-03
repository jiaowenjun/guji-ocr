// @vitest-environment jsdom
// 无小字页（空白页、衬纸、封面、部封面）：真实 DatasetWorkspace 与编辑器（只替换无布局能力的外壳），
// /dataset/scan-grid 由 fetch 模拟，服务端答 kind: "no_small_text"、大列为空。页面照常渲染——
// 不画格、不弹状态条，同一页重进不再请求。2026-12-03 这种页曾让整个工作区崩掉（纸面几何去取第一条大列），
// 所以这里断言的是「编辑器还在、控制台没有报错」，而不只是「没有横幅」。
import { act, createElement, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DatasetWorkspace } from "../src/components/dataset/DatasetWorkspace";
import type { PageEntry } from "../src/components/dataset/DatasetView";
import { paperGeometry } from "../src/components/dataset/paper-geometry";
import type { ScanGrid } from "../src/components/dataset/scan-grid";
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

/** 服务端对无小字页的结果（original_grid.no_small_text）加上来源 */
const NO_TEXT: ScanGrid & { ok: boolean } = {
  ok: true, kind: "no_small_text", reason: "no coherent small-text sequence after excluding large glyphs and page rules",
  width: 1893, height: 3280, bands: [], blank_cells: [], large_rows: [], centered_rows: [], rings: [],
  source: { requested: "original", kind: "original", fallback_reason: null },
};

describe("无小字页", () => {
  const entryOf = (page: number): PageEntry => {
    const stem = String(page).padStart(4, "0");
    return { page, image: `${stem}.jpg`, gj: `${stem}.gj`, width: 1130, height: 1690 };
  };
  let root: Root | null = null;
  let container: HTMLDivElement;
  const fetcher = vi.fn<(url: string | URL | Request) => Promise<Response>>();
  const props = (page: number, text: string | undefined) => ({
    entry: entryOf(page), config: KANGXI_DATASET, text, originalLoaded: true, dirty: false, saveStatus: { state: "saved" },
    cells: true, editorTheme: "light",
    onChange: vi.fn(), onDocChange: vi.fn(), onReset: vi.fn(), onFormat: vi.fn(), onAdvance: vi.fn(), busy: false,
  });
  const show = (page: number, text: string | undefined) => act(async () => root!.render(createElement(DatasetWorkspace, props(page, text))));
  /** 等 scan-grid 的 250ms 防抖与 fetch 落定 */
  const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 450)); });
  const scanRequests = () => fetcher.mock.calls.filter(([url]) => String(url) === "/dataset/scan-grid");

  async function open(page: number, text: string | undefined) {
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
    await show(page, text);
  }

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    vi.stubGlobal("ResizeObserver", class {
      observe() {}
      unobserve() {}
      disconnect() {}
    });
    fetcher.mockReset();
    fetcher.mockImplementation(async (url) => (String(url) === "/dataset/scan-grid"
      ? { ok: true, status: 200, json: async () => NO_TEXT }
      : { ok: false, status: 500, json: async () => ({}) }) as Response);
    vi.stubGlobal("fetch", fetcher);
  });

  afterEach(async () => {
    if (root) await act(async () => root!.unmount());
    root = null;
    document.body.replaceChildren();
    vi.unstubAllGlobals();
  });

  it("空白页（只有 @页号）照常打开：编辑器在、没有格也没有状态条、控制台没有报错；重进不再请求", async () => {
    const errors = vi.spyOn(console, "error").mockImplementation(() => {});
    await open(2811, "@2811\n");
    await settle();
    expect(scanRequests()).toHaveLength(1);
    expect(JSON.parse((scanRequests()[0] as unknown as [string, RequestInit])[1].body as string)).toEqual({ page: 2811, rings: true, source: "original" });
    expect(errors.mock.calls.map((call) => String(call[0])).join("\n")).not.toMatch(/An error occurred|Cannot read properties/);
    expect(container.querySelector(".cm-content")).not.toBeNull();
    expect(container.querySelector("[data-scan-grid]")).toBeNull();
    expect(container.querySelector('[role="status"]')).toBeNull();
    expect(container.textContent).not.toContain("重试");
    // 同一页重进（宿主回灌缓冲）：结果复用，不再请求
    await show(2811, "@2811\n");
    await settle();
    expect(scanRequests()).toHaveLength(1);
    expect(container.querySelector(".cm-content")).not.toBeNull();
    errors.mockRestore();
  });

  it("纸面几何：网格一条大列也没有（无小字页的结果）时按没有网格算，不崩", () => {
    const base = { config: null, page: 2811, entry: undefined, scanSize: { width: 1893, height: 3280 }, viewport: { width: 600, height: 1000 }, cols: 16, rows: 24, register: null };
    expect(paperGeometry({ ...base, grid: NO_TEXT })).toEqual(paperGeometry({ ...base, grid: undefined }));
  });
});
