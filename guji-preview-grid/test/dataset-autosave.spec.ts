// @vitest-environment jsdom
// 真实 DatasetView → 自动保存 → POST /dataset/save；只替换编辑器输入和无布局能力的外壳。
// 与应用入口一样包在 StrictMode 里：effect 先清一遍再重跑，卸载过的自动保存实例会原样挂回。
// fetch 里的 /dataset/save 模拟服务端：把 content 记为磁盘上的新内容，可让它失败或悬着不回。
import { StrictMode, act, createElement, useImperativeHandle, type ComponentProps, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { toast } from "sonner";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DatasetView } from "../src/components/dataset/DatasetView";
import type { GujiEditor } from "../src/components/editor/GujiEditor";
import type { DocChange } from "../src/components/editor/changes";
import type { SaveRequest } from "../src/components/dataset/autosave";
import { formatDocument } from "../src/components/dataset/format-document";
import { KANGXI_DATASET } from "../src/datasets/kangxi";

vi.mock("sonner", () => {
  const toast = Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), warning: vi.fn(), loading: vi.fn(), dismiss: vi.fn() });
  return { toast };
});
let editor: ComponentProps<typeof GujiEditor>;
vi.mock("../src/components/editor/GujiEditor", () => ({
  GujiEditor: (props: ComponentProps<typeof GujiEditor>) => {
    editor = props;
    useImperativeHandle(props.ref, () => ({ revealPosition: vi.fn(), insertText: vi.fn() }), []);
    return null;
  },
}));
vi.mock("../src/components/dataset/HeadwordStrip", () => ({ HeadwordStrip: () => null }));
vi.mock("../src/components/ui/resizable", () => {
  const panel = ({ children }: { children: ReactNode }) => createElement("div", null, children);
  return { ResizablePanelGroup: panel, ResizablePanel: panel, ResizableHandle: () => null };
});

const sources: Record<number, string> = { 1: "@1\n\n#甲乙\n", 2: "@2\n\n#戊己\n" };
/** 磁盘上的内容：服务端写盘后记在这里，重新挂载时编辑器从这里取 */
const disk: Record<number, string> = { ...sources };
/** 服务端对写盘请求的处置：ok 写盘；fail 拒收；hang 悬着不回 */
let saveBehavior: "ok" | "fail" | "hang";
const saves: SaveRequest[] = [];
const inFlight: Array<{ finish: () => void }> = [];
const typed = (from: number, to: number, insert: string): DocChange => ({ ops: [{ from, to, insert }], event: "input.type", t: 5 });

let root: Root | null;
let container: HTMLDivElement;
const button = (label: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === label)!;
const settle = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const header = () => [...container.querySelectorAll("*")].find((el) => el.textContent?.startsWith(".gj 编辑器"))?.textContent ?? "";
/** 编辑器里的两路通知按真实顺序到达：先报全文，再补逐处改动 */
async function type(next: string, ...changes: DocChange[]) {
  await act(async () => {
    editor.onChange(next);
    editor.onDocChange?.(changes);
  });
}
async function mount() {
  const toolbar = document.createElement("div");
  toolbar.id = "app-toolbar-slot";
  container = document.createElement("div");
  document.body.append(toolbar, container);
  root = createRoot(container);
  await act(async () => root.render(createElement(StrictMode, null, createElement(DatasetView))));
}
const saveCalls = () => saves.map(({ page, content, changes, reason }) => ({ page, content, changes, reason }));

beforeEach(async () => {
  localStorage.clear();
  saveBehavior = "ok";
  saves.length = 0;
  inFlight.length = 0;
  vi.clearAllMocks();
  for (const page of Object.keys(disk)) delete disk[Number(page)];
  Object.assign(disk, sources);
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    unobserve() {}
    disconnect() {}
  });
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/dataset/page-tool" && JSON.parse(String(init?.body)).action === "dataset-index") return {
      ok: true,
      json: async () => ({ ok: true, config: KANGXI_DATASET, pages: [1, 2].map((page) => ({
        page, image: `${page}.jpg`, width: 1130, height: 1679,
      })) }),
    };
    if (url === "/dataset/save") {
      expect(init?.keepalive).toBe(true);
      const request = JSON.parse(String(init?.body)) as SaveRequest;
      saves.push(request);
      if (saveBehavior === "hang") return new Promise((resolve) => inFlight.push({ finish: () => resolve({ ok: true, json: async () => ({ ok: true }) }) }));
      if (saveBehavior === "fail") return { ok: false, json: async () => ({ ok: false, error: "内容首行应为 @1，实际是 x" }) };
      disk[request.page] = request.content;
      return { ok: true, json: async () => ({ ok: true, recorded: request.changes.length + 1 }) };
    }
    const page = Number(/\/(\d+)\.gj$/.exec(url)?.[1]);
    if (!(page in disk)) throw new Error(`Unexpected fetch: ${url}`);
    return { ok: true, text: async () => disk[page] };
  }));
  vi.useFakeTimers();
  await mount();
});

afterEach(async () => {
  saveBehavior = "hang"; // 卸载时的最后一次送出不落到真实实现上
  if (root) await act(async () => root!.unmount());
  root = null;
  document.body.replaceChildren();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("校对改动自动保存", () => {
  it("没有保存按钮；停止输入后写盘，逐处改动随请求带出，写完回到「与数据集一致」", async () => {
    expect([...document.querySelectorAll("button")].some((b) => b.textContent === "保存")).toBe(false);
    expect(button("重置").disabled).toBe(true);
    expect(header()).toContain("与数据集一致");

    await type("@1\n\n#甲改\n", typed(5, 6, "改"));
    await type("@1\n\n#甲改*\n", { ops: [{ from: 7, to: 7, insert: "*" }], event: "input.hint", t: 6 });
    expect(header()).toContain("未保存 · 自动保存中…");
    expect(saves).toHaveLength(0);
    await settle(399);
    expect(saves).toHaveLength(0);
    await settle(1);
    expect(saveCalls()).toEqual([{
      page: 1, content: "@1\n\n#甲改*\n", reason: undefined,
      changes: [typed(5, 6, "改"), { ops: [{ from: 7, to: 7, insert: "*" }], event: "input.hint", t: 6 }],
    }]);
    expect(header()).toContain("与数据集一致");
    expect(button("重置").disabled).toBe(true);
    // 写盘的文本进了缓存：切走再回来，编辑器里是它而不是磁盘上的旧文本
    await act(async () => document.querySelector<HTMLButtonElement>('[aria-label="下一页"]')!.click());
    expect(editor.value).toBe(sources[2]);
    await act(async () => document.querySelector<HTMLButtonElement>('[aria-label="上一页"]')!.click());
    expect(editor.value).toBe("@1\n\n#甲改*\n");
    expect(header()).toContain("与数据集一致");
  });

  it("⌘S 立即写盘（不等防抖），并拦下浏览器的「存储页面」", async () => {
    await type("@1\n\n#甲改\n", typed(5, 6, "改"));
    // 真实按键落在聚焦的元素上，再冒泡到 window
    const press = async (init: KeyboardEventInit) => {
      const event = new KeyboardEvent("keydown", { bubbles: true, cancelable: true, ...init });
      await act(async () => { document.body.dispatchEvent(event); await vi.advanceTimersByTimeAsync(0); });
      return event;
    };
    expect((await press({ key: "s", metaKey: true })).defaultPrevented).toBe(true);
    expect(saves).toHaveLength(1);
    // 没有未写盘的改动时 ⌘S 什么都不发，但照样拦下浏览器
    expect((await press({ key: "S", ctrlKey: true })).defaultPrevented).toBe(true);
    expect(saves).toHaveLength(1);
  });

  it("写盘失败：改动留在编辑器里，表头写明原因；隔一会儿自动重试，写上后收起", async () => {
    saveBehavior = "fail";
    await type("@1\n\n#甲改\n", typed(5, 6, "改"));
    await settle(400);
    expect(saves).toHaveLength(1);
    expect(editor.value).toBe("@1\n\n#甲改\n");
    expect(header()).toContain("未保存：内容首行应为 @1，实际是 x");
    expect(toast.error).toHaveBeenCalledWith("@1 没保存上：内容首行应为 @1，实际是 x", expect.objectContaining({ duration: Infinity }));
    expect(button("重置").disabled).toBe(false);

    saveBehavior = "ok";
    await settle(1000);
    expect(saves).toHaveLength(2);
    expect(saves[1].changes).toEqual([typed(5, 6, "改")]); // 重试时逐处改动还在
    expect(header()).toContain("与数据集一致");
    expect(toast.dismiss).toHaveBeenCalledWith("autosave:1");
    expect(editor.value).toBe("@1\n\n#甲改\n");
  });

  it("写不上时点「重置」：丢弃改动回到已保存的内容，不再重试", async () => {
    saveBehavior = "fail";
    await type("@1\n\n#甲改\n", typed(5, 6, "改"));
    await settle(400);
    await act(async () => button("重置").click());
    expect(editor.value).toBe(sources[1]);
    expect(header()).toContain("与数据集一致");
    expect(localStorage.getItem("guji-draft:1")).toBeNull();
    saveBehavior = "ok";
    await settle(60000);
    expect(saves).toHaveLength(1);
  });

  it("翻页不等防抖：切走后未写盘的改动照常写盘，带原来的页码", async () => {
    await type("@1\n\n#甲改\n", typed(5, 6, "改"));
    await act(async () => document.querySelector<HTMLButtonElement>('[aria-label="下一页"]')!.click());
    expect(header()).toContain("与数据集一致"); // 第 2 页没有未写盘的改动
    await settle(400);
    expect(saves.map((s) => [s.page, s.content])).toEqual([[1, "@1\n\n#甲改\n"]]);
    expect(disk[1]).toBe("@1\n\n#甲改\n");
  });

  it("格式化即保存：不等防抖立刻写盘，整篇改写不带逐处改动、标明来自格式化", async () => {
    const source = "@1\n\n#甲乙\n丙 丁\n";
    await type(source);
    const { text: formatted } = formatDocument(source, KANGXI_DATASET.layout);
    expect(formatted).not.toBe(source);
    await act(async () => button("格式化").click());
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(saves).toHaveLength(1);
    expect(saves[0]).toMatchObject({ page: 1, content: formatted, changes: [], reason: "format" });
    expect(editor.value).toBe(formatted);
    expect(header()).toContain("与数据集一致");
    expect(toast.success).toHaveBeenLastCalledWith(expect.stringContaining("已格式化"));
  });

  it("写盘在途时再输入：等上一笔写完再送，同一页不并发，只带新来的改动", async () => {
    saveBehavior = "hang";
    await type("@1\n\n#甲改\n", typed(5, 6, "改"));
    await settle(400);
    expect(inFlight).toHaveLength(1);
    await type("@1\n\n#甲改*\n", { ops: [{ from: 7, to: 7, insert: "*" }], event: "input.hint", t: 6 });
    expect(header()).toContain("未保存 · 自动保存中…");
    expect(button("重置").disabled).toBe(true); // 在途时不动缓冲
    expect(button("格式化").disabled).toBe(true);
    await settle(400);
    expect(inFlight).toHaveLength(1);
    await act(async () => inFlight[0].finish());
    expect(inFlight).toHaveLength(2);
    expect(saves[1]).toMatchObject({ content: "@1\n\n#甲改*\n", changes: [{ ops: [{ from: 7, to: 7, insert: "*" }], event: "input.hint", t: 6 }] });
    await act(async () => inFlight[1].finish());
    expect(header()).toContain("与数据集一致");
    expect(button("格式化").disabled).toBe(false);
  });

  it("离开页面前把还没写盘的改动送出", async () => {
    await type("@1\n\n#甲改\n", typed(5, 6, "改"));
    saveBehavior = "hang";
    await act(async () => root.unmount());
    expect(saves.map((s) => [s.page, s.content])).toEqual([[1, "@1\n\n#甲改\n"]]);
    root = null;
  });
});

describe("离开页面时没写盘的改动", () => {
  const prompt = () => toast.mock.calls.map(([message, options]) => ({ message: String(message), options: options as { action: { onClick: () => void }; cancel: { onClick: () => void } } }))
    .find(({ message }) => message.includes("没保存上"));

  it("下次打开时提示；恢复即自动保存，丢弃即清除", async () => {
    saveBehavior = "fail";
    await type("@1\n\n#甲改\n", typed(5, 6, "改"));
    await settle(400);
    expect(localStorage.getItem("guji-draft:1")).toBe("@1\n\n#甲改\n");
    await act(async () => root.unmount());
    document.body.replaceChildren();

    saveBehavior = "ok";
    const before = saves.length;
    await mount();
    expect(editor.value).toBe(sources[1]); // 不悄悄替换编辑器里的内容
    expect(prompt()?.message).toBe("有 1 页改动没保存上");
    expect(saves).toHaveLength(before); // 没经用户同意不写盘

    await act(async () => prompt()!.options.action.onClick());
    expect(editor.value).toBe("@1\n\n#甲改\n");
    await settle(400);
    expect(saveCalls().at(-1)).toEqual({ page: 1, content: "@1\n\n#甲改\n", changes: [], reason: "restore" });
    expect(localStorage.getItem("guji-draft:1")).toBeNull();
    expect(header()).toContain("与数据集一致");
  });

  it("选择丢弃：清掉留存，什么都不写", async () => {
    saveBehavior = "fail";
    await type("@1\n\n#甲改\n");
    await act(async () => root.unmount());
    document.body.replaceChildren();
    expect(localStorage.getItem("guji-draft:1")).toBe("@1\n\n#甲改\n");

    await mount();
    const before = saves.length;
    await act(async () => prompt()!.options.cancel.onClick());
    expect(localStorage.getItem("guji-draft:1")).toBeNull();
    await settle(5000);
    expect(saves).toHaveLength(before);
    expect(editor.value).toBe(sources[1]);
    // 已保存过的页不留存，下次打开没有提示
    await act(async () => root!.unmount());
    document.body.replaceChildren();
    toast.mockClear();
    await mount();
    expect(prompt()).toBeUndefined();
  });

  it("没留下改动时不弹提示；写盘成功后清掉留存", async () => {
    expect(prompt()).toBeUndefined();
    await type("@1\n\n#甲改\n", typed(5, 6, "改"));
    expect(localStorage.getItem("guji-draft:1")).toBe("@1\n\n#甲改\n");
    await settle(400);
    expect(localStorage.getItem("guji-draft:1")).toBeNull();
  });
});
