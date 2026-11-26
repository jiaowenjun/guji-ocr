// @vitest-environment jsdom
// 编辑器工具栏「格式化并初校」：真实 DatasetView（只替换编辑器输入和无布局能力的外壳），与应用入口一样包在 StrictMode 里。
// 三步依次做、前一步成了才做下一步：格式化并写盘 → 标签改为「初校」→ 添加新页。fetch 里的 /dataset/save 模拟服务端写盘，
// /dataset/page-tool 记下 status、add 的先后，每一步都可以让它失败或悬着不回。
// 页上还有预览（未录的圈注、缺的 *）时先确认预览的那一段在 dataset-rings.spec.ts。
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

/** 第 1 页的草稿；standard 是它格式化之后的写法 */
const draft = "@1\n\n#甲乙\n丙 丁\n";
const standard = formatDocument(draft, KANGXI_DATASET.layout).text;
const sources: Record<number, string> = { 1: draft, 2: "@2\n\n#戊己\n", 3: "@3\n\n#庚辛\n" };
/** 磁盘上的内容：服务端写盘后记在这里 */
const disk: Record<number, string> = { ...sources };
type Behavior = "ok" | "fail" | "hang";
let saveBehavior: Behavior;
/** 服务端对改标签、添加新页的处置 */
const tool: { status: Behavior; add: Behavior } = { status: "ok", add: "ok" };
const saves: SaveRequest[] = [];
/** 悬着不回的请求的放行函数 */
const held: Array<() => void> = [];
const hold = () => new Promise<void>((resolve) => { held.push(resolve); });
/** 发出的请求按先后（只记 save、status、add、dataset-index） */
const calls: string[] = [];
/** 三步各自的请求，去掉其间重读清单的 */
const steps = () => calls.filter((call) => call !== "dataset-index");
/** 服务端的清单：页标签，以及新页 @3 加进来没有 */
const labels: Record<number, string> = { 1: "draft", 2: "draft" };
let added: boolean;
const typed = (from: number, to: number, insert: string): DocChange => ({ ops: [{ from, to, insert }], event: "input.type", t: 5 });

let root: Root | null;
let container: HTMLDivElement;
const buttons = () => [...document.querySelectorAll<HTMLButtonElement>("button")];
const button = (label: string) => buttons().find((b) => b.textContent === label)!;
/** 显示当前页标签的那个按钮（改标签菜单的触发器） */
const labelButton = () => buttons().find((b) => ["草稿", "初校", "精校"].includes(b.textContent ?? ""))!;
const header = () => [...container.querySelectorAll("*")].find((el) => el.textContent?.startsWith(".gj 编辑器"))?.textContent ?? "";
/** 让悬着的 promise 链落地：每一轮让出一个宏任务 */
const settle = async () => { for (let i = 0; i < 4; i++) await act(async () => { await vi.advanceTimersByTimeAsync(0); }); };
/** 编辑器里的两路通知按真实顺序到达：先报全文，再补逐处改动 */
async function type(next: string, ...changes: DocChange[]) {
  await act(async () => {
    editor.onChange(next);
    editor.onDocChange?.(changes);
  });
}
/** 点「格式化并初校」，等三步能走的都走完 */
const advance = async () => {
  await act(async () => button("格式化并初校").click());
  await settle();
};
/** 放行悬着的请求 */
const release = async () => {
  const pending = held.splice(0);
  await act(async () => { for (const go of pending) go(); });
  await settle();
};
async function mount() {
  const toolbar = document.createElement("div");
  toolbar.id = "app-toolbar-slot";
  container = document.createElement("div");
  document.body.append(toolbar, container);
  root = createRoot(container);
  await act(async () => root.render(createElement(StrictMode, null, createElement(DatasetView))));
  await settle();
}

beforeEach(async () => {
  localStorage.clear();
  saveBehavior = "ok";
  tool.status = "ok"; tool.add = "ok";
  saves.length = 0;
  held.length = 0;
  calls.length = 0;
  added = false;
  labels[1] = "draft";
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
    if (url === "/dataset/page-tool") {
      const body = JSON.parse(String(init?.body)) as { action: string; page: number; status?: string };
      if (body.action === "dataset-index") {
        calls.push("dataset-index");
        return {
          ok: true,
          json: async () => ({ ok: true, config: KANGXI_DATASET, pages: (added ? [1, 2, 3] : [1, 2]).map((page) => ({
            page, image: `${page}.jpg`, width: 1130, height: 1679, status: labels[page],
          })) }),
        };
      }
      if (body.action === "status") {
        calls.push("status");
        if (tool.status === "hang") await hold();
        if (tool.status === "fail") return { ok: false, json: async () => ({ ok: false, error: "manifest.json 被占用" }) };
        labels[body.page] = body.status!;
        return { ok: true, json: async () => ({ ok: true, page: body.page, status: body.status, label: "初校" }) };
      }
      if (body.action === "add") {
        calls.push("add");
        if (tool.add === "hang") await hold();
        if (tool.add === "fail") return { ok: false, json: async () => ({ ok: false, error: `页 ${body.page} 已在数据集中` }) };
        added = true;
        return { ok: true, json: async () => ({ ok: true, page: body.page, counts: { chars: 2, with_text: 2, unencoded: 0 }, summaries: ["前页续入：@1 字头「甲」余 2 段"] }) };
      }
      return { ok: false, status: 400, json: async () => ({ ok: false, error: "Unexpected action" }) };
    }
    if (url === "/dataset/save") {
      calls.push("save");
      const request = JSON.parse(String(init?.body)) as SaveRequest;
      saves.push(request);
      if (saveBehavior === "hang") await hold();
      if (saveBehavior === "fail") return { ok: false, json: async () => ({ ok: false, error: "内容首行应为 @1，实际是 x" }) };
      disk[request.page] = request.content;
      return { ok: true, json: async () => ({ ok: true, recorded: request.changes.length }) };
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

describe("编辑器工具栏「格式化并初校」", () => {
  it("三步依次做：格式化并写盘 → 标签改为「初校」→ 添加清单最大页的下一页，加完翻到新页", async () => {
    expect(standard).not.toBe(draft);
    expect(button("格式化并初校").title).toContain("页标签改为「初校」");
    await advance();
    expect(steps()).toEqual(["save", "status", "add"]);
    expect(saves).toEqual([{ page: 1, content: standard, changes: [], reason: "format" }]);
    expect(disk[1]).toBe(standard);
    expect(labels[1]).toBe("first");
    expect(added).toBe(true);
    expect(toast.success).toHaveBeenLastCalledWith("已添加 @3", expect.objectContaining({
      description: "字头 2 个，含释义 2，未编码 0；前页续入：@1 字头「甲」余 2 段",
    }));
    // 新页进了清单，翻过去了；本页的标签读回来是「初校」
    expect(header()).toContain(".gj 编辑器 · @3");
    expect(editor.value).toBe(sources[3]);
    expect(button("重置").disabled).toBe(true);
    expect(button("格式化并初校").disabled).toBe(false);
  });

  it("写盘悬着的时候不往下走：写上了才改标签、加页；其间加页、改标签、格式化的入口都停用，连点只加一页", async () => {
    saveBehavior = "hang";
    await advance();
    expect(steps()).toEqual(["save"]);
    expect(toast.success).not.toHaveBeenCalled();
    for (const label of ["格式化并初校", "格式化", "添加中…"]) expect(button(label).disabled, label).toBe(true);
    expect(labelButton().disabled).toBe(true);
    // 再点一下、按 Ctrl-⌥-F：都不响应
    button("格式化并初校").click();
    await act(async () => editor.onFormat!());
    expect(steps()).toEqual(["save"]);

    await release();
    expect(steps()).toEqual(["save", "status", "add"]);
    expect(header()).toContain(".gj 编辑器 · @3");
  });

  it("写盘没成功：不改标签、不加页；格式化的结果留在编辑器里，写上之后再点一次接着走完", async () => {
    saveBehavior = "fail";
    await advance();
    expect(steps()).toEqual(["save"]);
    expect(labels[1]).toBe("draft");
    expect(added).toBe(false);
    expect(editor.value).toBe(standard);
    expect(header()).toContain("未保存：内容首行应为 @1，实际是 x");
    expect(toast.error).toHaveBeenCalledWith("@1 没保存上：内容首行应为 @1，实际是 x", expect.objectContaining({ duration: Infinity }));
    expect(toast.success).not.toHaveBeenCalledWith("@1 标签已改为「初校」");
    expect(button("格式化并初校").disabled).toBe(false);

    saveBehavior = "ok";
    await advance();
    expect(steps()).toEqual(["save", "save", "status", "add"]);
    expect(saves[1]).toMatchObject({ page: 1, content: standard, reason: "format" }); // 重试仍是那次整篇改写
    expect(header()).toContain(".gj 编辑器 · @3");
  });

  it("已是标准写法、没有没写盘的改动：不写盘，直接改标签、加页", async () => {
    disk[1] = standard;
    await act(async () => root!.unmount());
    document.body.replaceChildren();
    await mount();
    expect(editor.value).toBe(standard);
    calls.length = 0;

    await advance();
    expect(steps()).toEqual(["status", "add"]);
    expect(saves).toEqual([]);
    expect(toast.success).toHaveBeenCalledWith("@1 已是标准写法，无需格式化");
    expect(labels[1]).toBe("first");
    expect(header()).toContain(".gj 编辑器 · @3");
  });

  it("已是标准写法，但还有没写盘的改动：先把它写上，写上了才改标签、加页", async () => {
    // 改一个字，写法仍是标准的；停止输入不到防抖时间就点
    const edited = standard.replace("丙", "丁");
    expect(edited).not.toBe(standard);
    expect(formatDocument(edited, KANGXI_DATASET.layout).text).toBe(edited);
    const change = typed(standard.indexOf("丙"), standard.indexOf("丙") + 1, "丁");
    await type(edited, change);
    expect(header()).toContain("未保存 · 自动保存中…");
    expect(steps()).toEqual([]);

    await advance();
    expect(steps()).toEqual(["save", "status", "add"]);
    expect(saves).toHaveLength(1);
    // 送出的是键入的那一笔改动，不是整篇改写
    expect(saves[0]).toMatchObject({ page: 1, content: edited, changes: [change] });
    expect(saves[0]!.reason).toBeUndefined();
    expect(disk[1]).toBe(edited);
    expect(toast.success).toHaveBeenCalledWith("@1 已是标准写法，无需格式化");
    expect(header()).toContain(".gj 编辑器 · @3");
  });

  it("改标签没成功：不加页。格式化的结果已经写盘，出错通知留着；再点一次从改标签接着做", async () => {
    tool.status = "fail";
    await advance();
    expect(steps()).toEqual(["save", "status"]);
    expect(disk[1]).toBe(standard);
    expect(added).toBe(false);
    expect(header()).toContain(".gj 编辑器 · @1");
    expect(toast.error).toHaveBeenCalledWith("manifest.json 被占用", { duration: Infinity });
    expect(button("格式化并初校").disabled).toBe(false);

    tool.status = "ok";
    await advance();
    expect(steps()).toEqual(["save", "status", "status", "add"]);
    expect(saves).toHaveLength(1);
    expect(header()).toContain(".gj 编辑器 · @3");
  });

  it("改标签悬着的时候不加页；加页、改标签的入口都停用", async () => {
    tool.status = "hang";
    await advance();
    expect(steps()).toEqual(["save", "status"]);
    expect(button("格式化并初校").disabled).toBe(true);
    expect(labelButton().disabled).toBe(true);
    expect(toast.success).toHaveBeenLastCalledWith("@1 已格式化（占位空格→* 1 处；流式＋均式排版、括号归一、字头独占一行）并保存 0001.gj");

    await release();
    expect(steps()).toEqual(["save", "status", "add"]);
  });

  it("添加新页没成功：格式化、改标签的结果留着，出错通知说明原因，入口恢复", async () => {
    tool.add = "fail";
    await advance();
    expect(steps()).toEqual(["save", "status", "add"]);
    expect(disk[1]).toBe(standard);
    expect(labels[1]).toBe("first");
    expect(toast.error).toHaveBeenLastCalledWith("添加 @3 失败", expect.objectContaining({ description: "页 3 已在数据集中", duration: Infinity }));
    expect(header()).toContain(".gj 编辑器 · @1");
    expect(button("格式化并初校").disabled).toBe(false);
    expect(button("添加新页").disabled).toBe(false);
    expect(labelButton().disabled).toBe(false);
  });

  it("添加进行中：加页、改标签、格式化的入口都停用，加完恢复", async () => {
    tool.add = "hang";
    await advance();
    expect(steps()).toEqual(["save", "status", "add"]);
    expect(toast.loading).toHaveBeenLastCalledWith("正在添加 @3…");
    for (const label of ["格式化并初校", "格式化", "添加中…"]) expect(button(label).disabled, label).toBe(true);
    expect(labelButton().disabled).toBe(true);
    await act(async () => editor.onFormat!());
    expect(toast.success).not.toHaveBeenCalledWith("@1 已是标准写法，无需格式化");

    await release();
    expect(header()).toContain(".gj 编辑器 · @3");
    for (const label of ["格式化并初校", "格式化", "添加新页"]) expect(button(label).disabled, label).toBe(false);
    expect(labelButton().disabled).toBe(false);
  });

  it("单独点「添加新页」：进行中同样停用改标签与格式化的入口，不改标签", async () => {
    tool.add = "hang";
    await act(async () => button("添加新页").click());
    await settle();
    expect(steps()).toEqual(["add"]);
    expect(button("添加中…").disabled).toBe(true);
    expect(button("格式化").disabled).toBe(true);
    expect(button("格式化并初校").disabled).toBe(true);
    expect(labelButton().disabled).toBe(true);
    expect(saves).toEqual([]);

    await release();
    expect(header()).toContain(".gj 编辑器 · @3");
    expect(labels[1]).toBe("draft");
  });

  it("「格式化」照旧只格式化并写盘：不改标签、不加页；两个按钮挨着，「格式化并初校」在后", async () => {
    const format = button("格式化");
    expect(format.nextElementSibling).toBe(button("格式化并初校"));
    expect(format.disabled).toBe(false);
    await act(async () => format.click());
    await settle();
    expect(steps()).toEqual(["save"]);
    expect(labels[1]).toBe("draft");
    expect(added).toBe(false);
    expect(header()).toContain(".gj 编辑器 · @1");
  });
});
