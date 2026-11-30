// @vitest-environment jsdom
// 真实 DatasetView → IR → 原图台 → 编辑器定位；只替换编辑器输入和无布局能力的外壳。
// 独立成文件：原图字格的识别结果按图片名缓存在模块里，图片名不与其他用例共用。
import { act, createElement, useImperativeHandle, type ComponentProps, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DatasetView } from "../src/components/dataset/DatasetView";
import type { GujiEditor } from "../src/components/editor/GujiEditor";
import type { ScanGrid } from "../src/components/dataset/scan-grid";
import { KANGXI_DATASET, parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";
import { loadScanImages, gridFor, ringsFor } from "./helpers/scan-grid-fixture";

let editor: ComponentProps<typeof GujiEditor>;
const revealPosition = vi.fn();
const insertText = vi.fn();
vi.mock("../src/components/editor/GujiEditor", () => ({
  GujiEditor: (props: ComponentProps<typeof GujiEditor>) => {
    editor = props;
    useImperativeHandle(props.ref, () => ({ revealPosition, insertText }), []);
    return null;
  },
}));
vi.mock("../src/components/dataset/HeadwordStrip", () => ({ HeadwordStrip: () => null }));
vi.mock("../src/components/ui/resizable", () => {
  const panel = ({ children }: { children: ReactNode }) => createElement("div", null, children);
  return { ResizablePanelGroup: panel, ResizablePanel: panel, ResizableHandle: () => null };
});

interface Book { image: string; source: string; grid: ScanGrid }
const books = new Map<number, Book>();
let root: Root | null = null;
let container: HTMLDivElement;

const scanHints = () => [...container.querySelectorAll<HTMLElement>("[data-scan-hint]")];
const rings = () => [...container.querySelectorAll<HTMLElement>("[data-scan-ring]")];
const button = (label: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === label)!;
let opened = 0;
/** 等原图字格识别的防抖请求 */
const settle = async () => { await act(async () => { await vi.advanceTimersByTimeAsync(250); }); await loadScanImages(container); };
/** 打开一页：source 是数据集里的 .gj，原图字格与圈注照 reference（缺省即 source）给出 */
async function openPage(source: string, reference = source) {
  // 每次换一个图片名：识别结果按图片名缓存在模块里，同一页会沿用上一条用例的结果。
  books.clear();
  const doc = parseKangxiDocument(reference);
  const page = layout3(doc)[0];
  books.set(1, { image: `l${++opened}.jpg`, source, grid: { ...gridFor(page), rings: ringsFor(doc, page) } });
  const toolbar = document.createElement("div");
  toolbar.id = "app-toolbar-slot";
  container = document.createElement("div");
  document.body.append(toolbar, container);
  root = createRoot(container);
  await act(async () => root!.render(createElement(DatasetView)));
  await settle();
  expect(container.querySelectorAll("[data-scan-band]")).toHaveLength(8);
}
/** 原图台按半尺寸显示（1130×1679 → 565×839.5）并错开 (100, 50)：落点须按显示矩形换算回原图像素 */
function showStage() {
  const image = () => container.querySelector("img")!;
  image().parentElement!.getBoundingClientRect = () => ({ left: 100, top: 50, width: 565, height: 839.5 }) as DOMRect;
  const point = (x: number, y: number) => ({ clientX: 100 + x / 2, clientY: 50 + y / 2 });
  /** 原图小格的中心（gridFor 的大列框：第 i 列 = [1000−(i+1)·120, 168+i, 1000−i·120, 1564+i]） */
  const cell = (band: number, col: number, row: number) => {
    const [x1, y1, x2, y2] = [1000 - (band + 1) * 120, 168 + band, 1000 - band * 120, 1564 + band];
    return point(x1 + (col + 0.5) / 2 * (x2 - x1), y1 + (row + 0.5) / 24 * (y2 - y1));
  };
  return { image, point, cell };
}

/** 浏览器双击的真实事件顺序：两下 mousedown／mouseup／click，最后一个 dblclick，都落在同一个点。
 *  target 每次现取：第一下点掉的提示按钮随即消失，第二下落到图上 */
async function doubleClick(target: () => Element, at: { clientX: number; clientY: number }) {
  for (const detail of [1, 2]) {
    await act(async () => {
      for (const type of ["mousedown", "mouseup", "click"]) {
        target().dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, detail, ...at }));
      }
    });
  }
  await act(async () => {
    target().dispatchEvent(new MouseEvent("dblclick", { bubbles: true, cancelable: true, detail: 2, ...at }));
  });
}
/** 编辑器照命令改写缓冲（真实 insertText 的行为），提示补上后随之消失 */
const applyInserts = () =>
  insertText.mockImplementation((at: number, text: string) => editor.onChange(editor.value.slice(0, at) + text + editor.value.slice(at)));

beforeEach(() => {
  revealPosition.mockReset().mockImplementation((position: number) => editor.onCursor?.(position));
  insertText.mockReset();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/dataset/page-tool") {
      return { ok: true, json: async () => ({ ok: true, config: KANGXI_DATASET, pages: [...books].map(([page, { image }]) => ({ page, image, width: 1130, height: 1679 })) }) };
    }
    if (url === "/dataset/scan-grid") {
      const { grid } = books.get(JSON.parse(String(init?.body)).page as number)!;
      return { ok: true, json: async () => ({ ok: true, ...grid }) };
    }
    const gj = /\/(\d+)\.gj$/.exec(url);
    if (gj) return { ok: true, text: async () => books.get(Number(gj[1]))!.source };
    throw new Error(`Unexpected fetch: ${url}`);
  }));
  vi.useFakeTimers();
});

afterEach(async () => {
  if (root) await act(async () => root!.unmount());
  root = null;
  document.body.replaceChildren();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("双击原图字格定位（数据集校对区）", () => {
  // 右起第 1 大列：字头占 0–1 行；小字自动分列，右小列 乙乙乙*、左小列 又乙乙乙，各占第 2–5 行
  const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n";

  it("定位到该格的字符之后，与双击渲染图同一落点并点亮两侧字格；原图格线没画出来时照常", async () => {
    await openPage(reference);
    expect(scanHints()).toEqual([]);
    // 默认字格关：原图侧没有格线
    expect(container.querySelector(".scan-cell-rule")).toBeNull();
    const { image, point, cell } = showStage();

    await doubleClick(image, cell(0, 1, 3));
    expect(revealPosition.mock.calls).toEqual([[reference.indexOf("乙") + 2]]);
    expect(container.querySelector(".m-char-active")?.textContent).toBe("乙");
    const outline = container.querySelector<HTMLElement>("[data-scan-active]")!;
    expect(outline.dataset.scanActive).toBe("0");
    expect(parseFloat(outline.style.top)).toBeCloseTo(3 / 24 * 100, 3);

    // 左小列
    revealPosition.mockClear();
    await doubleClick(image, cell(0, 0, 2));
    expect(revealPosition.mock.calls).toEqual([[reference.indexOf("又") + 1]]);
    expect(container.querySelector(".m-char-active")?.textContent).toBe("又");
    // 大字格：按整格定位到字头之后
    revealPosition.mockClear();
    await doubleClick(image, cell(0, 1, 1));
    expect(revealPosition.mock.calls).toEqual([[reference.indexOf("甲") + 1]]);
    // * 空位
    revealPosition.mockClear();
    await doubleClick(image, cell(0, 1, 5));
    expect(revealPosition.mock.calls).toEqual([[reference.indexOf("*") + 1]]);

    // 没有排到字的空格、各大列之外（右纸边）、缺的大列：没有字可定位
    revealPosition.mockClear();
    await doubleClick(image, cell(0, 1, 6));
    await doubleClick(image, cell(0, 0, 8));
    await doubleClick(image, point(1060, 800));
    await doubleClick(image, cell(7, 1, 3));
    expect(revealPosition).not.toHaveBeenCalled();
    expect(editor.value).toBe(reference); // 只定位，不改文本
  });

  it("字格开关不改变落点：定位靠的是识别结果，不是画出来的格线", async () => {
    await openPage(reference);
    await act(async () => button("字格关").click());
    // 一个开关：两栏格线同时画出
    expect(container.querySelectorAll(".scan-cell-rule")).toHaveLength(8 * 28);
    expect(container.querySelector(".m-lines")?.getAttribute("data-cells")).toBe("on");
    const { image, cell } = showStage();
    await doubleClick(image, cell(0, 1, 3));
    expect(revealPosition.mock.calls).toEqual([[reference.indexOf("乙") + 2]]);
    await act(async () => button("字格开").click());
    expect(container.querySelector(".scan-cell-rule")).toBeNull();
    expect(container.querySelector(".m-lines")?.getAttribute("data-cells")).toBe("off");
    await doubleClick(image, cell(0, 1, 3));
    expect(revealPosition.mock.calls).toEqual([[reference.indexOf("乙") + 2], [reference.indexOf("乙") + 2]]);
  });

  it("双击落在缺 * 提示上只是补上，不定位", async () => {
    const edited = reference.replace("*", "");
    await openPage(reference);
    await act(async () => editor.onChange(edited));
    const [mark] = scanHints();
    expect(mark!.dataset.scanHint).toBe("certain");
    applyInserts();
    const { image, cell } = showStage();
    // 第一下点在提示上，补上后提示消失，第二下和 dblclick 都落到图上
    await doubleClick(() => scanHints()[0] ?? image(), cell(0, 1, 5));
    expect(insertText.mock.calls).toEqual([[edited.indexOf("又"), "*"]]);
    expect(scanHints()).toEqual([]);
    expect(revealPosition).not.toHaveBeenCalled();
    expect(editor.value).toBe(reference);
  });

  it("双击落在未录的圈注上只是补圈注，不定位", async () => {
    const reference = "@1\n\n#(增)甲\n乙乙乙乙\n";
    const edited = reference.replace("#(增)", "#");
    await openPage(reference);
    await act(async () => editor.onChange(edited));
    expect(rings().map((ring) => [ring.dataset.scanRing, ring.tagName])).toEqual([["pending", "BUTTON"]]);
    applyInserts();
    const { image, point } = showStage();
    // 圆心在右起第 1 大列中轴、第 1／2 行的行界上
    await doubleClick(() => rings().find((ring) => ring.tagName === "BUTTON") ?? image(), point(940, 168 + (1564 - 168) / 24));
    expect(insertText.mock.calls).toEqual([[edited.indexOf("#甲"), "#(增)"]]);
    expect(rings().map((ring) => [ring.dataset.scanRing, ring.tagName])).toEqual([["done", "SPAN"]]);
    expect(revealPosition).not.toHaveBeenCalled();
    expect(editor.value).toBe(edited.replace("#甲", "#(增)#甲"));
  });
});
