// @vitest-environment jsdom
// 真实 DatasetView → IR → 原图空格对齐 → 编辑器与原图两侧的提示；只替换编辑器输入和无布局能力的外壳。
// 独立于 dataset-preview.spec.ts：原图字格的识别结果按图片名缓存在模块里，那边先前用例存下的旧格式结果
// 没有锚点行字段，会让这里拿不到提示。
import { act, createElement, useImperativeHandle, type ComponentProps, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DatasetView } from "../src/components/dataset/DatasetView";
import type { GujiEditor } from "../src/components/editor/GujiEditor";
import type { ScanGrid } from "../src/components/dataset/scan-grid";
import { KANGXI_DATASET, parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";
import { gridFor } from "./helpers/scan-grid-fixture";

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
const matrixHints = () => [...container.querySelectorAll<HTMLElement>("[data-cell-hint]")];
const button = (label: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === label)!;
// 翻页按钮经工具栏插槽渲染在校对区之外
const pageButton = (label: string) => document.querySelector<HTMLButtonElement>(`[aria-label="${label}"]`)!;
let opened = 0;
/** 等原图字格识别的防抖请求（切页后同样要等） */
const settle = () => act(async () => { await vi.advanceTimersByTimeAsync(250); });
/** 打开若干页：source 是数据集里的 .gj，原图字格检测与 reference（缺省即 source）一致 */
async function openPages(list: Array<{ source: string; reference?: string }>) {
  // 每页换一个图片名：识别结果按图片名缓存在模块里，同一页会沿用上一条用例的结果。
  books.clear();
  for (const [k, { source, reference = source }] of list.entries()) {
    books.set(k + 1, { image: `p${++opened}.jpg`, source, grid: gridFor(layout3(parseKangxiDocument(reference))[0]) });
  }
  const toolbar = document.createElement("div");
  toolbar.id = "app-toolbar-slot";
  container = document.createElement("div");
  document.body.append(toolbar, container);
  root = createRoot(container);
  await act(async () => root!.render(createElement(DatasetView)));
  await settle(); // 挂载时那次防抖请求
  expect(container.querySelectorAll("[data-scan-band]")).toHaveLength(8);
}
const openPage = (source: string) => openPages([{ source }]);
const rightClick = (el: HTMLElement) => el.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2 }));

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

describe("原图空格 → 缺 * 提示（数据集校对区）", () => {
  it("转写与原图一致时没有提示；删去一个 * 后三处都标出，点原图侧或渲染图侧即补上", async () => {
    const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n";
    await openPage(reference);
    expect(scanHints()).toEqual([]);
    expect(matrixHints()).toEqual([]);
    expect(editor.hints).toEqual([]);
    /** 渲染图上各字格的字（阅读序）：版面的样子 */
    const cells = () => [...container.querySelectorAll(".m-cell")].map((cell) => cell.textContent);
    const original = cells();
    expect(original).toEqual(["乙", "乙", "乙", " ", "又", "乙", "乙", "乙"]);

    const edited = reference.replace("*", "");
    await act(async () => editor.onChange(edited));
    const at = edited.indexOf("又");
    expect(scanHints().map((mark) => mark.dataset.scanHint)).toEqual(["certain"]);
    expect(editor.hints).toEqual([{ id: "0:1:5", pos: at, insert: "*", title: scanHints()[0].title, uncertain: false }]);
    expect(scanHints()[0].title).toContain("右起第1大列 · 右小列 · 第6行");
    // 渲染图按补上 * 之后排：标记盖在 * 自己的格上（最右大列的右小列第 6 行 = 版框第 16 列），格里的 * 就是补上之后
    // 这里的样子；「又」被挤到左小列顶上——版面与原图那份转写一模一样，说明相同
    expect(matrixHints().map((mark) => [mark.dataset.cellHint, mark.dataset.cellHintKey])).toEqual([["certain", "0:1:5"]]);
    expect([matrixHints()[0].textContent, matrixHints()[0].className, matrixHints()[0].style.gridColumn, matrixHints()[0].style.gridRow])
      .toEqual(["*", "m-cell-hint m-cell-hint-star", "16 / 17", "6 / 7"]);
    expect(matrixHints()[0].title).toBe(scanHints()[0].title);
    expect(cells()).toEqual(original);

    await act(async () => scanHints()[0].click());
    expect(insertText.mock.calls).toEqual([[at, "*"]]);
    await act(async () => matrixHints()[0].click());
    expect(insertText.mock.calls).toEqual([[at, "*"], [at, "*"]]);
    expect(editor.value).toBe(edited); // 组件不替用户改文本，只把命令交给编辑器
    // 真补上之后：提示消失，版面一格不动（预览时就已经是补上之后的样子）
    await act(async () => editor.onChange(reference));
    expect([scanHints(), matrixHints(), editor.hints]).toEqual([[], [], []]);
    expect(cells()).toEqual(original);
  });

  it("字格开关不影响三处提示：格线开或关，原图侧、渲染图侧与编辑器侧的标记照旧", async () => {
    const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n";
    await openPage(reference);
    await act(async () => editor.onChange(reference.replace("*", "")));
    expect(scanHints()).toHaveLength(1);
    await act(async () => button("字格关").click());
    expect(container.querySelector(".scan-cell-rule")).not.toBeNull();
    expect(scanHints()).toHaveLength(1);
    expect(editor.hints).toHaveLength(1);
    expect(matrixHints()).toHaveLength(1);
    await act(async () => button("字格开").click());
    expect(container.querySelector(".scan-cell-rule")).toBeNull();
    expect(scanHints()).toHaveLength(1);
    expect(matrixHints()).toHaveLength(1);
  });

  it("落点不确定的提示：三处都是浅色并写明不能确定，左键在区间开头补上", async () => {
    const reference = "@1\n\n#甲\n乙乙*乙乙\n#乙\n丙\n";
    await openPage(reference);
    const edited = reference.replace("*", "乙乙");
    await act(async () => editor.onChange(edited));
    const [mark] = scanHints();
    expect(mark!.dataset.scanHint).toBe("uncertain");
    expect(mark!.title).toContain("落点在此区间内不能确定");
    const [hint] = editor.hints!;
    expect(hint).toMatchObject({ id: "0:1:4", insert: "*", uncertain: true });
    expect(edited.slice(hint!.pos, hint!.pos + 1)).toBe("乙");
    expect(matrixHints().map((cell) => cell.dataset.cellHint)).toEqual(["uncertain"]);
    expect(matrixHints()[0].title).toBe(mark!.title);
    // 照样是 * 自己的一格，格里的 * 颜色浅
    expect([matrixHints()[0].textContent, matrixHints()[0].className]).toEqual(["*", "m-cell-hint m-cell-hint-star m-cell-hint-uncertain"]);

    await act(async () => mark!.click());
    expect(insertText.mock.calls).toEqual([[hint!.pos, "*"]]);
    expect(editor.value).toBe(edited);
  });

  it("渲染图侧：右键删除提示，三处一起消失、不动文本", async () => {
    const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n";
    await openPages([{ source: reference.replace("*", ""), reference }]);
    expect(matrixHints()).toHaveLength(1);

    await act(async () => rightClick(matrixHints()[0]));
    expect(matrixHints()).toEqual([]);
    expect(scanHints()).toEqual([]);
    expect(editor.hints).toEqual([]);
    expect(insertText).not.toHaveBeenCalled();
    expect(container.textContent).toContain(".gj 编辑器 · @1 · 与数据集一致");
  });

  it("右键删除提示：三处一起消失、不动文本，继续编辑不再出现；换页后恢复显示", async () => {
    const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n", next = "@2\n\n#乙\n丙丙丙*又丙丙丙\n";
    await openPages([{ source: reference.replace("*", ""), reference }, { source: next.replace("*", ""), reference: next }]);
    expect(scanHints()).toHaveLength(1);
    expect(editor.hints).toHaveLength(1);
    expect(matrixHints()).toHaveLength(1);

    // 原图侧右键
    await act(async () => rightClick(scanHints()[0]));
    expect(scanHints()).toEqual([]);
    expect(editor.hints).toEqual([]);
    expect(matrixHints()).toEqual([]);
    expect(container.textContent).toContain(".gj 编辑器 · @1 · 与数据集一致"); // 没有改动文本

    // 继续编辑：同一原图格不再报
    await act(async () => editor.onChange(reference.replace("*", "").replace("甲", "丁")));
    expect(editor.value).toContain("#丁");
    expect(editor.hints).toEqual([]);
    expect(matrixHints()).toEqual([]);

    // 编辑器侧右键（第二页）：标记把提示交还编辑器的回调
    await act(async () => pageButton("下一页").click());
    await settle();
    expect(container.textContent).toContain(".gj 编辑器 · @2");
    expect(editor.hints).toHaveLength(1);
    expect(matrixHints()).toHaveLength(1);
    await act(async () => editor.onDismissHint!(editor.hints![0]));
    expect(scanHints()).toEqual([]);
    expect(editor.hints).toEqual([]);
    expect(matrixHints()).toEqual([]);

    // 换页即清：回到第一页，提示重新出现
    await act(async () => pageButton("上一页").click());
    await settle();
    expect(container.textContent).toContain(".gj 编辑器 · @1");
    expect(scanHints()).toHaveLength(1);
    expect(editor.hints).toHaveLength(1);
    expect(matrixHints()).toHaveLength(1);
  });
});
