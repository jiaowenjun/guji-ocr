// @vitest-environment jsdom
// 编辑器工具栏「格式化并初校」：真实 DatasetView（只替换编辑器输入和无布局能力的外壳），与应用入口一样包在 StrictMode 里。
// 依次做、前一件成了才做下一件：格式化并写盘 → 一次加页请求（后端先改标签并落盘、成了再加页）→ 翻到新页。
// 加页的响应带回最新清单，页面不再重读；响应里没有清单时照旧重读。fetch 里的 /dataset/save 模拟服务端写盘，
// /dataset/page-tool 记下 add 的先后，改标签、加页各自都可以让它失败或悬着不回。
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
import { truncateOverflow } from "../src/components/dataset/format-overflow";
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
/** 服务端对改标签、添加新页的处置（改标签并进加页请求，先于加页） */
const tool: { status: Behavior; add: Behavior } = { status: "ok", add: "ok" };
/** 加页的响应带不带清单 */
let addReturnsIndex: boolean;
/** 加页请求里捎带的改标签，按先后 */
const relabels: Array<{ page: number; to: string }> = [];
const saves: SaveRequest[] = [];
/** 悬着不回的请求的放行函数 */
const held: Array<() => void> = [];
const hold = () => new Promise<void>((resolve) => { held.push(resolve); });
/** 发出的请求按先后（记 save、add、dataset-index） */
const calls: string[] = [];
/** 去掉重读清单的 */
const steps = () => calls.filter((call) => call !== "dataset-index");
/** 服务端的清单：页标签，以及新页 @3 加进来没有 */
const labels: Record<number, string> = { 1: "draft", 2: "draft" };
let added: boolean;
const indexPages = () => (added ? [1, 2, 3] : [1, 2]).map((page) => ({
  page, image: `${page}.jpg`, width: 1130, height: 1679, status: labels[page],
}));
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
  addReturnsIndex = true;
  relabels.length = 0;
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
      const body = JSON.parse(String(init?.body)) as { action: string; page: number; setStatus?: { page: number; to: string } };
      if (body.action === "dataset-index") {
        calls.push("dataset-index");
        return { ok: true, json: async () => ({ ok: true, config: KANGXI_DATASET, pages: indexPages() }) };
      }
      if (body.action === "add") {
        calls.push("add");
        // 捎带的改标签先做：没改成，后面的加页不做
        const relabel = body.setStatus;
        if (relabel) {
          relabels.push(relabel);
          if (tool.status === "hang") await hold();
          if (tool.status === "fail") return { ok: false, json: async () => ({ ok: false, error: `页 ${relabel.page} 不在数据集中` }) };
          labels[relabel.page] = relabel.to;
        }
        if (tool.add === "hang") await hold();
        if (tool.add === "fail") return { ok: false, json: async () => ({ ok: false, error: `页 ${body.page} 已在数据集中` }) };
        added = true;
        return { ok: true, json: async () => ({
          ok: true, page: body.page, counts: { chars: 2, with_text: 2, unencoded: 0 }, summaries: ["前页续入：@1 字头「甲」余 2 段"],
          // 后端读不到清单时不带这一项
          ...(addReturnsIndex ? { index: { ok: true, config: KANGXI_DATASET, pages: indexPages() } } : {}),
        }) };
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
  it("依次做：格式化并写盘 → 一次加页请求先改标签后加页，清单随响应回来、不再重读，加完翻到新页", async () => {
    expect(standard).not.toBe(draft);
    expect(button("格式化并初校").title).toContain("页标签改为「初校」");
    await advance();
    expect(steps()).toEqual(["save", "add"]);
    expect(relabels).toEqual([{ page: 1, to: "first" }]);
    expect(saves).toEqual([{ page: 1, content: standard, changes: [], reason: "format" }]);
    expect(disk[1]).toBe(standard);
    expect(labels[1]).toBe("first");
    expect(added).toBe(true);
    // 挂载时读过清单（严格模式下两遍），加页之后没有再读：用的是加页响应里带回来的
    expect(calls.lastIndexOf("dataset-index")).toBeLessThan(calls.indexOf("save"));
    expect(toast.success).toHaveBeenLastCalledWith("已添加 @3", expect.objectContaining({
      description: "字头 2 个，含释义 2，未编码 0；前页续入：@1 字头「甲」余 2 段；@1 标签已改为「初校」",
    }));
    // 新页进了清单，翻过去了；本页的标签读回来是「初校」
    expect(header()).toContain(".gj 编辑器 · @3");
    expect(labelButton().textContent).toContain("初校");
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
    expect(steps()).toEqual(["save", "add"]);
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
    expect(relabels).toEqual([]);
    expect(button("格式化并初校").disabled).toBe(false);

    saveBehavior = "ok";
    await advance();
    expect(steps()).toEqual(["save", "save", "add"]);
    expect(saves[1]).toMatchObject({ page: 1, content: standard, reason: "format" }); // 重试仍是那次整篇改写
    expect(header()).toContain(".gj 编辑器 · @3");
  });

  it("已是标准写法、没有没写盘的改动：不写盘，直接加页（请求里捎带改标签）", async () => {
    disk[1] = standard;
    await act(async () => root!.unmount());
    document.body.replaceChildren();
    await mount();
    expect(editor.value).toBe(standard);
    calls.length = 0;

    await advance();
    expect(steps()).toEqual(["add"]);
    expect(relabels).toEqual([{ page: 1, to: "first" }]);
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
    expect(steps()).toEqual(["save", "add"]);
    expect(saves).toHaveLength(1);
    // 送出的是键入的那一笔改动，不是整篇改写
    expect(saves[0]).toMatchObject({ page: 1, content: edited, changes: [change] });
    expect(saves[0]!.reason).toBeUndefined();
    expect(disk[1]).toBe(edited);
    expect(toast.success).toHaveBeenCalledWith("@1 已是标准写法，无需格式化");
    expect(header()).toContain(".gj 编辑器 · @3");
  });

  it("改标签没成功：不加页，标签也没变。格式化的结果已经写盘，出错通知留着；再点一次接着做完", async () => {
    tool.status = "fail";
    await advance();
    expect(steps()).toEqual(["save", "add"]);
    expect(relabels).toEqual([{ page: 1, to: "first" }]);
    expect(disk[1]).toBe(standard);
    expect(labels[1]).toBe("draft");
    expect(added).toBe(false);
    expect(header()).toContain(".gj 编辑器 · @1");
    expect(labelButton().textContent).toContain("草稿");
    expect(toast.error).toHaveBeenLastCalledWith("添加 @3 失败", expect.objectContaining({ description: "页 1 不在数据集中", duration: Infinity }));
    expect(button("格式化并初校").disabled).toBe(false);

    tool.status = "ok";
    await advance();
    expect(steps()).toEqual(["save", "add", "add"]);
    expect(saves).toHaveLength(1);
    expect(header()).toContain(".gj 编辑器 · @3");
  });

  it("改标签悬着的时候不加页；加页、改标签的入口都停用", async () => {
    tool.status = "hang";
    await advance();
    expect(steps()).toEqual(["save", "add"]);
    expect(button("格式化并初校").disabled).toBe(true);
    expect(labelButton().disabled).toBe(true);
    expect(toast.success).toHaveBeenLastCalledWith("@1 已格式化（占位空格→* 1 处；流式＋均式排版、括号归一、字头独占一行）并保存 0001.gj");

    await release();
    expect(steps()).toEqual(["save", "add"]);
    expect(header()).toContain(".gj 编辑器 · @3");
  });

  it("添加新页没成功：格式化、改标签的结果留着，出错通知说明原因，入口恢复；再点一次把页加上", async () => {
    tool.add = "fail";
    await advance();
    expect(steps()).toEqual(["save", "add"]);
    expect(disk[1]).toBe(standard);
    expect(labels[1]).toBe("first");
    expect(labelButton().textContent).toContain("初校");
    expect(toast.error).toHaveBeenLastCalledWith("添加 @3 失败", expect.objectContaining({ description: "页 3 已在数据集中", duration: Infinity }));
    expect(header()).toContain(".gj 编辑器 · @1");
    expect(button("格式化并初校").disabled).toBe(false);
    expect(button("添加新页").disabled).toBe(false);
    expect(labelButton().disabled).toBe(false);

    tool.add = "ok";
    await advance();
    expect(steps()).toEqual(["save", "add", "add"]);
    expect(saves).toHaveLength(1);
    expect(header()).toContain(".gj 编辑器 · @3");
  });

  it("添加进行中：加页、改标签、格式化的入口都停用，加完恢复", async () => {
    tool.add = "hang";
    await advance();
    expect(steps()).toEqual(["save", "add"]);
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
    expect(relabels).toEqual([]); // 单独加页不捎带改标签
  });

  it("加页的响应没带清单（后端读不到）：照旧重读一遍清单，再翻到新页", async () => {
    addReturnsIndex = false;
    await advance();
    expect(calls.slice(-3)).toEqual(["save", "add", "dataset-index"]);
    expect(calls.slice(0, -3).every((call) => call === "dataset-index")).toBe(true);
    expect(labels[1]).toBe("first");
    expect(header()).toContain(".gj 编辑器 · @3");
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

describe("点格式化：排不进版面的页尾截去", () => {
  /** 一条排满的大列：字头 2 行 + 44 个小字两小列各 22 行；8 条正好排满，第 9 条是「丁」 */
  const column = "#甲\n" + "乙".repeat(44) + "\n";
  const full = "@1\n\n" + column.repeat(8);
  const spill = full + "#丁\n戊戊\n";
  const standard = formatDocument(full, KANGXI_DATASET.layout).text;
  const formatted = formatDocument(spill, KANGXI_DATASET.layout).text;
  const sent = () => saves.map((save) => [save.content, save.reason, save.changes.map((change) => change.event)]);
  const note = "正文排了 9 大列、版面只有 8 大列，第 9 大列起的 3 字已截去（自「丁戊戊」起）";

  it("格式化的全文先写盘，溢出的第 9 大列作为单独一步截去、再写盘；渲染图只剩 8 大列，通知里写明截了什么", async () => {
    await type(spill);
    expect(container.querySelectorAll(".m-band")).toHaveLength(9);
    await act(async () => button("格式化").click());
    await settle();
    expect(sent()).toEqual([[formatted, "format", []], [standard, undefined, ["input.format-truncate"]]]);
    // 历史里那一步改动：把第 9 大列（连同前面的空行和字头的 #）换成一个换行
    const [op] = saves[1]!.changes[0]!.ops;
    expect(formatted.slice(op!.from, op!.to).replace(/[\s#]/g, "")).toBe("丁戊戊");
    expect(formatted.slice(0, op!.from) + op!.insert).toBe(standard);
    expect(disk[1]).toBe(standard);
    expect(editor.value).toBe(standard);
    expect(container.querySelectorAll(".m-band")).toHaveLength(8);
    expect(header()).toContain("与数据集一致");
    expect(toast.success).toHaveBeenLastCalledWith(`@1 已格式化（流式＋均式排版、括号归一、字头独占一行；${note}）并保存 0001.gj`);
    // 再点一次：没有要截的了，也已是标准写法
    saves.length = 0;
    await act(async () => button("格式化").click());
    await settle();
    expect(saves).toEqual([]);
    expect(toast.success).toHaveBeenLastCalledWith("@1 已是标准写法，无需格式化");
  });

  it("已是标准写法、只是页尾溢出（从前格式化留下的）：照样截，不说「无需格式化」", async () => {
    await type(formatted);
    expect(formatDocument(formatted, KANGXI_DATASET.layout).text).toBe(formatted);
    await act(async () => button("格式化").click());
    await settle();
    expect(sent()).toEqual([[standard, undefined, ["input.format-truncate"]]]);
    expect(disk[1]).toBe(standard);
    expect(toast.success).toHaveBeenLastCalledWith(`@1 已格式化（${note}）并保存 0001.gj`);
  });

  it("页尾的注释行（页尾待核）不是正文：留在最后", async () => {
    const comment = "// 页尾待核：OCR 余文「丁戊」2 字，库文邻文「丁戊」，请核对末列原图";
    await type(spill + comment + "\n");
    await act(async () => button("格式化").click());
    await settle();
    expect(editor.value).toBe(`${standard}${comment}\n`);
    expect(disk[1]).toBe(`${standard}${comment}\n`);
  });

  it("「格式化并初校」也先截断再加页：盘上的本页是截断之后的，新页的页首从它续", async () => {
    await type(spill);
    await advance();
    expect(steps()).toEqual(["save", "save", "add"]);
    expect(disk[1]).toBe(standard);
    expect(labels[1]).toBe("first");
    expect(header()).toContain(".gj 编辑器 · @3");
  });
  it("格式化的写盘还没回来时用户又改了缓冲：截断不做，新改的文本留着；再点一次只把页尾截掉", async () => {
    await type(spill);
    saveBehavior = "hang";
    await act(async () => button("格式化").click());
    await settle();
    expect(saves.map((save) => [save.content, save.reason])).toEqual([[formatted, "format"]]); // 格式化全文的写盘悬着
    const typed = formatted.replace("乙", "丙");
    saveBehavior = "ok";
    await type(typed);
    await release();
    expect(saves.map((save) => save.content)).toEqual([formatted, typed]);
    expect(editor.value).toBe(typed); // 手里的截断结果没有盖上去
    expect(toast.success).not.toHaveBeenCalled();
    // 再点一次：格式化之后的文本没再变，只截页尾
    await act(async () => button("格式化").click());
    await settle();
    expect(saves.slice(2).map((save) => [save.content, save.reason, save.changes.map((change) => change.event)])).toEqual([
      [truncateOverflow(typed, KANGXI_DATASET.layout)!.text, undefined, ["input.format-truncate"]],
    ]);
    expect(disk[1]).toBe(truncateOverflow(typed, KANGXI_DATASET.layout)!.text);
  });
});
