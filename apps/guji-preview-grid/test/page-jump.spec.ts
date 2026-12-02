// @vitest-environment jsdom
// 跳页：真实 DatasetView（只替换编辑器输入和无布局能力的外壳），与应用入口一样包在 StrictMode 里。
// 记住上次停的页、Ctrl+G 打开面板、输入页码回车跳、上一个／下一个草稿、最近位置、缩略图松手跳、焦点回到打开前的地方；
// 卷部大纲（后台取）到位后的宽缩略图、「卷 › 部」、说明里的卷部。纯函数（存储、找草稿、输入解析、缩略图的坐标与画法）也在这里测。
import { StrictMode, act, createElement, useImperativeHandle, type ComponentProps, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DatasetView } from "../src/components/dataset/DatasetView";
import type { GujiEditor } from "../src/components/editor/GujiEditor";
import { findStatus, parsePageInput, type PageEntry } from "../src/components/dataset/page-entry";
import {
  parseRecent, readLastPage, readRecent, remember, RECENT_MAX, writeLastPage, writeRecent,
} from "../src/components/dataset/page-nav-store";
import { drawMinimap, pageAtX, statusRuns, xOfPage } from "../src/components/dataset/page-minimap";
import type { OutlineSegment } from "../src/components/dataset/page-outline";
import { useDatasetOutline } from "../src/components/dataset/use-dataset-outline";
import { KANGXI_DATASET } from "../src/datasets/kangxi";

vi.mock("sonner", () => {
  const toast = Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), warning: vi.fn(), loading: vi.fn(), dismiss: vi.fn() });
  return { toast };
});
vi.mock("../src/components/editor/GujiEditor", () => ({
  // 编辑器换成一个可聚焦的空壳：Ctrl+G 要在它聚焦时生效，面板关了焦点要回到它
  GujiEditor: (props: ComponentProps<typeof GujiEditor>) => {
    useImperativeHandle(props.ref, () => ({ revealPosition: vi.fn(), insertText: vi.fn() }), []);
    return createElement("div", { className: "cm-editor" }, createElement("div", { className: "cm-content", tabIndex: 0, "data-testid": "editor" }));
  },
}));
vi.mock("../src/components/dataset/HeadwordStrip", () => ({ HeadwordStrip: () => null }));
vi.mock("../src/components/ui/resizable", () => {
  const panel = ({ children }: { children: ReactNode }) => createElement("div", null, children);
  return { ResizablePanelGroup: panel, ResizablePanel: panel, ResizablePanelHandle: () => null, ResizableHandle: () => null };
});

/** 8 页：草稿在 @2、@5，精校在 @8，其余初校 */
const labels: Record<number, string> = { 2: "draft", 5: "draft", 8: "final" };
const pages: PageEntry[] = Array.from({ length: 8 }, (_, k) => ({
  page: k + 1, image: `${k + 1}.jpg`, gj: `${k + 1}.gj`, width: 1130, height: 1679, status: labels[k + 1],
}));
const texts: Record<number, string> = Object.fromEntries(pages.map((p) => [p.page, `@${p.page}\n\n#甲乙\n`]));
/** 卷部大纲：子集上（一部、丶部）→ 子集中（人部…），@9 起的段在清单之外 */
const outline: OutlineSegment[] = [
  { page: 1, juan: "子集上", radical: "一" }, { page: 3, juan: "子集上", radical: "丶" },
  { page: 5, juan: "子集中", radical: "人" }, { page: 9, juan: "子集中", radical: "儿" },
];
let outlineOk: boolean;
/** 这次的大纲请求悬着不回，直到 releaseOutline() */
let outlineHang: boolean;
let releaseOutline: (() => void) | null = null;
/** 大纲请求发了几次（StrictMode 下首次挂载会发两次，第一次被取消） */
const outlineCalls: number[] = [];

let root: Root | null;
let container: HTMLDivElement;
/** 让挂起的 promise、Radix 关面板后延迟还焦点的那一拍都落地 */
const settle = async (ms = 10) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const panelButtons = () => [...document.querySelectorAll<HTMLButtonElement>('[data-slot="popover-content"] button')];
const panelButton = (label: string) => panelButtons().find((b) => b.textContent === label)!;
const panelLabels = () => [...document.querySelectorAll('[data-slot="popover-content"] span')].map((s) => s.textContent);
/** 大纲到手：工具栏缩略图的说明带上了卷部 */
const outlineReady = () => until(() => document.querySelector("canvas")?.getAttribute("aria-valuetext")?.includes("部") === true);
/** 等到条件成立（最多 2 秒）：全量并跑时取文本、还焦点都比单跑慢 */
const until = async (cond: () => boolean) => {
  for (let i = 0; i < 200 && !cond(); i++) await settle();
  expect(cond()).toBe(true);
};
async function mount() {
  document.body.replaceChildren(document.createElement("div"));
  document.body.firstChild!.id = "app-toolbar-slot";
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => root!.render(createElement(StrictMode, null, createElement(DatasetView))));
  await settle();
}
const buttons = () => [...document.querySelectorAll<HTMLButtonElement>("button")];
/** 跳页触发器：文案是「@页码」 */
const trigger = () => buttons().find((b) => /^@\d+/.test(b.textContent ?? ""))!;
const at = () => Number(trigger().textContent!.slice(1));
const editor = () => document.querySelector<HTMLElement>('[data-testid="editor"]')!;
const input = () => document.querySelector<HTMLInputElement>("#page-jump-input");
const panelText = () => document.querySelector("[data-slot=popover-content]")?.textContent ?? "";
const key = (target: EventTarget, k: string, init: KeyboardEventInit = {}) =>
  act(async () => { target.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...init })); });
const openJump = () => key(editor(), "g", { ctrlKey: true });
const typeQuery = (value: string) => act(async () => {
  const el = input()!;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});

beforeEach(async () => {
  vi.clearAllMocks();
  outlineOk = true;
  outlineHang = false;
  releaseOutline = null;
  outlineCalls.length = 0;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    unobserve() {}
    disconnect() {}
  });
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/dataset/page-tool") {
      const action = JSON.parse(String(init?.body)).action;
      if (action === "dataset-index") return { ok: true, json: async () => ({ ok: true, config: KANGXI_DATASET, pages }) };
      if (action === "dataset-outline") {
        outlineCalls.push(outlineCalls.length);
        if (outlineHang) return new Promise((resolve) => { releaseOutline = () => resolve({ ok: true, json: async () => ({ ok: false, error: "悬着之后失败" }) }); });
        return outlineOk
          ? { ok: true, json: async () => ({ ok: true, segments: outline }) }
          : { ok: false, status: 400, json: async () => ({ ok: false, error: "爬取库不可用" }) };
      }
    }
    const page = Number(/\/(\d+)\.gj$/.exec(url)?.[1]);
    if (page in texts) return { ok: true, text: async () => texts[page] };
    throw new Error(`Unexpected fetch: ${url}`);
  }));
  await mount();
});

afterEach(async () => {
  if (root) await act(async () => root!.unmount());
  root = null;
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

describe("位置存储与纯函数", () => {
  it("最近位置：离开的页放最前，重复的只留一次，最多 8 页；存坏的内容读成空或被核掉", () => {
    let list: number[] = [];
    for (const page of [10, 20, 30, 10, 40, 50, 60, 70, 80, 90]) list = remember(list, page);
    expect(list).toHaveLength(RECENT_MAX);
    // 第二次的 10 排到前面，最早的 20 被挤出去
    expect(list).toEqual([90, 80, 70, 60, 50, 40, 10, 30]);
    expect(parseRecent([3, "x", 0, -1, 1.5, 3, null, 7])).toEqual([3, 7]);
    expect(parseRecent("nope")).toEqual([]);

    writeLastPage("s", 1961);
    expect(readLastPage("s")).toBe(1961);
    expect(readLastPage("other")).toBeNull();
    writeLastPage("s2", 0);
    expect(readLastPage("s2")).toBeNull();
    writeRecent("s", list);
    expect(readRecent("s")).toEqual(list);
    localStorage.setItem("guji-page-nav:recent:bad", "{not json");
    expect(readRecent("bad")).toEqual([]);
    localStorage.setItem("guji-page-nav:last:bad", "abc");
    expect(readLastPage("bad")).toBeNull();
  });

  it("找草稿：从当前位置往后／往前找头一页，到头没有返回 -1", () => {
    const drafts = new Set(["draft"] as const);
    expect(findStatus(pages, 0, 1, drafts)).toBe(1);
    expect(findStatus(pages, 1, 1, drafts)).toBe(4);
    expect(findStatus(pages, 4, 1, drafts)).toBe(-1);
    expect(findStatus(pages, 4, -1, drafts)).toBe(1);
    expect(findStatus(pages, 1, -1, drafts)).toBe(-1);
    expect(findStatus(pages, 7, -1, new Set(["final"] as const))).toBe(-1); // 不含自己
  });

  it("输入解析：只认数字，可带 @、空白、前导零", () => {
    expect(parsePageInput("1961")).toBe(1961);
    expect(parsePageInput(" @0961 ")).toBe(961);
    expect(parsePageInput("@2000")).toBe(2000);
    for (const bad of ["", "@", "0", "19a", "-5", "1.5", "１２"]) expect(parsePageInput(bad)).toBeNull();
  });

  it("缩略图的坐标：横坐标与清单位置互算，两端夹住", () => {
    for (const count of [8, 1662, 7427]) {
      expect(pageAtX(-5, 120, count)).toBe(0);
      expect(pageAtX(120, 120, count)).toBe(count - 1);
      expect(pageAtX(119.999, 120, count)).toBe(count - 1);
      for (const i of [0, 1, Math.floor(count / 2), count - 1]) {
        expect(pageAtX(xOfPage(i, 120, count), 120, count)).toBe(i);
      }
    }
    expect(pageAtX(50, 0, 8)).toBe(0);
    expect(pageAtX(50, 120, 0)).toBe(0);
    expect(xOfPage(3, 0, 0)).toBe(0);
    expect(pageAtX(75, 120, 8)).toBe(5);
  });

  it("缩略图的并段与画法：初校精校铺底、草稿叠上去且至少一个设备像素宽、游标压在当前页那一格的中点", () => {
    expect(statusRuns(pages)).toEqual([[0, 1, "first"], [1, 2, "draft"], [2, 4, "first"], [4, 5, "draft"], [5, 7, "first"], [7, 8, "final"]]);
    expect(statusRuns([])).toEqual([]);

    const fills: Array<[string, number, number]> = [];
    const order: string[] = [];
    const ctx = {
      fillStyle: "",
      setTransform: (...a: number[]) => { order.push(`transform ${a.join(",")}`); },
      clearRect: () => { order.push("clear"); },
      save: () => { order.push("save"); },
      beginPath: () => { order.push("path"); },
      roundRect: () => { order.push("round"); },
      rect: () => { order.push("rect"); },
      clip: () => { order.push("clip"); },
      restore: () => { order.push("restore"); },
      fillRect(x: number, _y: number, w: number, h: number) { fills.push([this.fillStyle, x, w]); order.push(`fill ${x},${w}x${h}`); },
    };
    drawMinimap(ctx as unknown as CanvasRenderingContext2D, 120, 12, 2, statusRuns(pages), pages.length, 5);
    expect(order.slice(0, 6)).toEqual(["transform 2,0,0,2,0,0", "clear", "save", "path", "round", "clip"]);
    expect(order.at(-1)).toBe("restore");
    // 每页 15px：草稿 @2 在 15–30、@5 在 60–75
    expect(fills.filter(([s]) => s === "#b4b0aa")).toEqual([["#b4b0aa", 15, 15], ["#b4b0aa", 60, 15]]);
    expect(fills.filter(([s]) => s === "#45ad7f")).toEqual([["#45ad7f", 105, 15]]);
    // 游标：第 6 页（下标 5）的中点 82.5，白边 3 宽、深线 1 宽
    expect(fills.slice(-2)).toEqual([["rgba(255, 255, 255, 0.85)", 81, 3], ["#1c1917", 82, 1]]);

    // 300 页里夹一页草稿：一页只有 0.4px，不到一个设备像素（0.5px），按 0.5 画
    fills.length = 0;
    const many: PageEntry[] = Array.from({ length: 300 }, (_, k) => ({ ...pages[0], page: k + 1, status: k === 100 ? "draft" : undefined }));
    drawMinimap(ctx as unknown as CanvasRenderingContext2D, 120, 12, 2, statusRuns(many), many.length, 0);
    const [[draftStyle, draftX, draftW]] = fills.filter(([s]) => s === "#b4b0aa");
    expect(draftStyle).toBe("#b4b0aa");
    expect(draftX).toBeCloseTo(40); // 第 101 页从 1/3 处起
    expect(draftW).toBe(0.5);
  });
});

describe("校对页跳页", () => {
  it("触发器只显示 @页码，位置在提示里；整份页清单的下拉没有了", () => {
    expect(at()).toBe(1);
    expect(trigger().title).toBe("跳页（Ctrl+G）· 第 1 / 8 页");
    expect(buttons().some((b) => b.textContent?.includes("页清单"))).toBe(false);
    const strip = document.querySelector("canvas")!;
    expect(strip.getAttribute("aria-valuenow")).toBe("1");
    expect(strip.getAttribute("aria-valuemin")).toBe("1");
    expect(strip.getAttribute("aria-valuemax")).toBe("8");
  });

  it("停在哪页记在 localStorage 里，重新挂载回到那一页；顺序翻页不进最近位置", async () => {
    await act(async () => buttons().find((b) => b.getAttribute("aria-label") === "下一页")!.click());
    expect(at()).toBe(2);
    expect(readLastPage(KANGXI_DATASET.id)).toBe(2);
    expect(readRecent(KANGXI_DATASET.id)).toEqual([]);
    await act(async () => root!.unmount());
    root = null;
    await mount();
    expect(at()).toBe(2);
  });

  it("记过的页不在清单里时从第一页起；没记过也从第一页起", async () => {
    await act(async () => root!.unmount());
    writeLastPage(KANGXI_DATASET.id, 7738);
    await mount();
    expect(at()).toBe(1);
  });

  it("编辑器里按 Ctrl+G 打开面板：输入框聚焦并全选，输页码回车跳过去，焦点回到编辑器", async () => {
    editor().focus();
    await openJump();
    expect(input()).not.toBeNull();
    expect(document.activeElement).toBe(input());
    expect([input()!.selectionStart, input()!.selectionEnd]).toEqual([0, 1]);
    expect(panelText()).toContain("@1–@8 · 8 页");
    await typeQuery("6");
    expect(panelText()).toContain("回车跳到 @6 · 初校");
    await key(input()!, "Enter");
    expect(input()).toBeNull();
    expect(at()).toBe(6);
    await until(() => document.activeElement === editor());
    expect(readRecent(KANGXI_DATASET.id)).toEqual([1]);
  });

  it("不是清单里的页码不跳并说明；别的写法提示输页码；@ 和前导零都认", async () => {
    await openJump();
    await typeQuery("9");
    expect(panelText()).toContain("@9 不在清单内（@1–@8）");
    await key(input()!, "Enter");
    expect(at()).toBe(1);
    expect(input()).not.toBeNull();
    await typeQuery("abc");
    expect(panelText()).toContain("请输入页码");
    await typeQuery("@0003");
    await key(input()!, "Enter");
    expect(at()).toBe(3);
  });

  it("↑↓ 微调一页、Shift ×10，两端夹住；输的就是当前页时回车只关面板", async () => {
    await openJump();
    await key(input()!, "ArrowUp");
    expect(input()!.value).toBe("2");
    await key(input()!, "ArrowUp", { shiftKey: true });
    expect(input()!.value).toBe("8");
    await key(input()!, "ArrowUp", { shiftKey: true });
    expect(input()!.value).toBe("8");
    await key(input()!, "ArrowDown");
    expect(input()!.value).toBe("7");
    await key(input()!, "Enter");
    expect(at()).toBe(7);
    await openJump();
    await key(input()!, "Enter");
    expect(input()).toBeNull();
    expect(at()).toBe(7);
  });

  it("上一个／下一个草稿直达，到头的那个停用；跳转离开的页进最近位置，点一下回去", async () => {
    await openJump();
    await typeQuery("3");
    await key(input()!, "Enter");
    await openJump();
    const next = () => buttons().find((b) => b.textContent?.startsWith("下一个草稿"))!;
    const prev = () => buttons().find((b) => b.textContent?.startsWith("上一个草稿"))!;
    expect(next().textContent).toBe("下一个草稿 @5");
    expect(prev().textContent).toBe("上一个草稿 @2");
    await act(async () => next().click());
    expect(at()).toBe(5);
    await openJump();
    expect(next().disabled).toBe(true);
    expect(next().textContent).toBe("下一个草稿");
    expect(panelText()).toContain("最近位置@3");
    await act(async () => buttons().find((b) => b.textContent === "@3")!.click());
    expect(at()).toBe(3);
    expect(readRecent(KANGXI_DATASET.id)).toEqual([5, 3, 1]);
  });

  it("点触发器也能打开，Esc 关闭；面板外面点着关的不抢焦点", async () => {
    await act(async () => trigger().click());
    expect(input()).not.toBeNull();
    await key(document.activeElement!, "Escape");
    await settle();
    expect(input()).toBeNull();

    await act(async () => trigger().click());
    expect(input()).not.toBeNull();
    // 面板外面有个按钮被点：它拿到焦点，面板关掉后焦点还留在它那里
    const outside = buttons().find((b) => b.getAttribute("aria-label") === "下一页")!;
    await act(async () => {
      outside.focus();
      outside.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, pointerId: 7 }));
    });
    await settle();
    expect(input()).toBeNull();
    expect(document.activeElement).toBe(outside);
  });

  it("只有 Ctrl+G 打开：带 Shift、带 ⌘、或不带 Ctrl 的 g 都不开", async () => {
    editor().focus();
    await key(editor(), "g", { ctrlKey: true, shiftKey: true });
    await key(editor(), "g", { metaKey: true });
    await key(editor(), "g");
    expect(input()).toBeNull();
    await openJump();
    expect(input()).not.toBeNull();
  });

  it("缩略图：按下拖动只预览，松手跳一次；拖出色带再松手是取消", async () => {
    const strip = document.querySelector("canvas")!;
    strip.getBoundingClientRect = () => ({ left: 0, top: 0, right: 120, bottom: 12, width: 120, height: 12, x: 0, y: 0 }) as DOMRect;
    const Pointer = typeof PointerEvent === "function" ? PointerEvent : MouseEvent;
    const pointer = (type: string, clientX: number) => act(async () => {
      strip.dispatchEvent(new Pointer(type, { bubbles: true, cancelable: true, clientX, clientY: 6, pointerId: 1, button: 0 }));
    });
    await pointer("pointerdown", 75);
    expect(document.body.textContent).toContain("松手跳到 @6");
    expect(at()).toBe(1);
    await pointer("pointermove", 15);
    expect(document.body.textContent).toContain("松手跳到 @2");
    expect(at()).toBe(1);
    await pointer("pointerup", 15);
    expect(at()).toBe(2);
    expect(readRecent(KANGXI_DATASET.id)).toEqual([1]);
    expect(strip.getAttribute("aria-valuenow")).toBe("2");
    await pointer("pointerdown", 60);
    await pointer("pointerup", 400);
    expect(at()).toBe(2);
    expect(document.body.textContent).not.toContain("松手跳到");
  });
});

describe("卷部大纲", () => {
  it("清单到手后在后台取一次；工具栏缩略图的说明和面板里的提示都带上卷部", async () => {
    await outlineReady();
    expect(outlineCalls.length).toBeGreaterThanOrEqual(1);
    expect(document.querySelector("canvas")!.getAttribute("aria-valuetext")).toBe("@1 · 初校 · 子集上 · 一部");
    await openJump();
    await typeQuery("5");
    expect(panelText()).toContain("回车跳到 @5 · 草稿 · 子集中 · 人部");
    await key(input()!, "ArrowDown");
    expect(panelText()).toContain("回车跳到 @4 · 初校 · 子集上 · 丶部");
  });

  it("面板里的宽缩略图标着卷名；「卷 › 部」里点一个部跳到它的头一页，点一卷看那一卷的部", async () => {
    await outlineReady();
    await openJump();
    await until(() => panelText().includes("卷 › 部"));
    const canvases = document.querySelectorAll("canvas");
    expect(canvases).toHaveLength(2); // 工具栏的窄条＋面板里的宽条
    expect(canvases[1].style.width).toBe("336px");
    expect(panelLabels()).toEqual(expect.arrayContaining(["子集上", "子集中"])); // 色带下面的卷名
    const chips = () => panelButtons().map((b) => b.textContent);
    expect(chips()).toEqual(expect.arrayContaining(["子集上", "子集中", "一部", "丶部"]));
    expect(chips()).not.toContain("人部"); // 当前在子集上，只列这一卷的部
    await act(async () => panelButton("丶部").click());
    await until(() => !input());
    expect(at()).toBe(3);
    // 现在在 @3（子集上·丶部）：点「子集中」看它的部，再点人部跳过去
    await openJump();
    await until(() => panelText().includes("卷 › 部"));
    await act(async () => panelButton("子集中").click());
    expect(chips()).toEqual(expect.arrayContaining(["人部"]));
    expect(chips()).not.toContain("丶部");
    expect(panelButton("人部").title).toBe("人部 · 清单里自 @5");
    expect(panelButton("子集上").title).toBe("子集上 · 清单里 @1–@4");
    await act(async () => panelButton("人部").click());
    await until(() => !input());
    expect(at()).toBe(5);
    // 翻了页，之前点的卷不再算：跟着回到当前页所在的卷
    await openJump();
    await until(() => panelText().includes("卷 › 部"));
    expect(chips()).toEqual(expect.arrayContaining(["人部"]));
    expect(chips()).not.toContain("一部");
  });

  it("缩略图拖动时的预览也带卷部", async () => {
    await outlineReady();
    const strip = document.querySelector("canvas")!;
    strip.getBoundingClientRect = () => ({ left: 0, top: 0, right: 120, bottom: 12, width: 120, height: 12, x: 0, y: 0 }) as DOMRect;
    const Pointer = typeof PointerEvent === "function" ? PointerEvent : MouseEvent;
    await act(async () => {
      strip.dispatchEvent(new Pointer("pointerdown", { bubbles: true, cancelable: true, clientX: 75, clientY: 6, pointerId: 1, button: 0 }));
    });
    expect(document.body.textContent).toContain("松手跳到 @6 · 初校 · 子集中 · 人部");
  });

  it("大纲取不到时面板照常用：宽缩略图还在，没有卷名、刻度和「卷 › 部」，提示里也没有卷部", async () => {
    outlineOk = false;
    await act(async () => root!.unmount());
    root = null;
    await mount();
    await until(() => outlineCalls.length >= 1);
    await settle();
    expect(document.querySelector("canvas")!.getAttribute("aria-valuetext")).toBe("@1 · 初校");
    await openJump();
    await typeQuery("5");
    expect(document.querySelector('[data-slot="popover-content"] [aria-live]')!.textContent).toBe("回车跳到 @5 · 草稿");
    expect(document.querySelectorAll("canvas")).toHaveLength(2);
    expect(panelText()).not.toContain("卷 › 部");
    expect(panelLabels()).not.toContain("子集上");
    await key(input()!, "Enter");
    expect(at()).toBe(5);
  });

  it("清单末页变了才再取一次；没变不重取；换了新清单、新的还没到之前先用着旧的", async () => {
    await outlineReady();
    let latest: OutlineSegment[] | null | undefined;
    const Probe = ({ list }: { list: readonly PageEntry[] | null }) => {
      latest = useDatasetOutline(list);
      return null;
    };
    const more: PageEntry[] = [...pages, { page: 9, image: "9.jpg", gj: "9.gj", width: 1130, height: 1679 }];
    const host = document.createElement("div");
    document.body.append(host);
    const probe = createRoot(host);
    try {
      await act(async () => probe.render(createElement(StrictMode, null, createElement(Probe, { list: pages }))));
      await until(() => Array.isArray(latest));
      expect(latest).toEqual(outline);
      const n = outlineCalls.length;
      await act(async () => probe.render(createElement(StrictMode, null, createElement(Probe, { list: [...pages] }))));
      await settle();
      expect(outlineCalls.length).toBe(n); // 末页没变
      outlineHang = true;
      await act(async () => probe.render(createElement(StrictMode, null, createElement(Probe, { list: more }))));
      await until(() => outlineCalls.length > n);
      expect(latest).toEqual(outline); // 新的还没回来，先用着旧的
      await act(async () => releaseOutline!());
      await settle();
      expect(latest).toBeNull(); // 回来说没有
    } finally {
      await act(async () => probe.unmount());
      host.remove();
    }
  });
});
