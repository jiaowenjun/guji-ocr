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

let source = "";
let image = "";
let scanGrid: ScanGrid | null = null;
let root: Root | null = null;
let container: HTMLDivElement;

const scanHints = () => [...container.querySelectorAll<HTMLElement>("[data-scan-hint]")];
const button = (label: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === label)!;
let opened = 0;
/** 数据集里的 .gj 与原图字格检测结果一致（都不缺 *）；等到识别结果到位 */
async function openPage(reference: string) {
  // 每条用例换一个图片名：识别结果按图片名缓存在模块里，同一页沿用上一条用例的结果。
  image = `p${++opened}.jpg`;
  source = reference;
  scanGrid = gridFor(layout3(parseKangxiDocument(reference))[0]);
  const toolbar = document.createElement("div");
  toolbar.id = "app-toolbar-slot";
  container = document.createElement("div");
  document.body.append(toolbar, container);
  root = createRoot(container);
  await act(async () => root!.render(createElement(DatasetView)));
  await act(async () => { await vi.advanceTimersByTimeAsync(250); }); // 挂载时那次防抖请求
  expect(container.querySelectorAll("[data-scan-band]")).toHaveLength(8);
}

beforeEach(() => {
  revealPosition.mockReset().mockImplementation((position: number) => editor.onCursor?.(position));
  insertText.mockReset();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url === "/dataset/page-tool") return { ok: true, json: async () => ({ ok: true, config: KANGXI_DATASET, pages: [{ page: 1, image, width: 1130, height: 1679 }] }) };
    if (url === "/dataset/scan-grid") return { ok: true, json: async () => ({ ok: true, ...scanGrid }) };
    if (/\/\d+\.gj$/.test(url)) return { ok: true, text: async () => source };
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
  it("转写与原图一致时没有提示；删去一个 * 后编辑器与原图两侧都标出，点原图侧即补上", async () => {
    const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n";
    await openPage(reference);
    expect(scanHints()).toEqual([]);
    expect(editor.hints).toEqual([]);

    const edited = reference.replace("*", "");
    await act(async () => editor.onChange(edited));
    const at = edited.indexOf("又");
    expect(scanHints().map((mark) => mark.dataset.scanHint)).toEqual(["certain"]);
    expect(editor.hints).toEqual([{ pos: at, insert: "*", title: scanHints()[0].title }]);
    expect(scanHints()[0].title).toContain("右起第1大列 · 右小列 · 第6行");

    await act(async () => scanHints()[0].click());
    expect(insertText.mock.calls).toEqual([[at, "*"]]);
    expect(editor.value).toBe(edited); // 组件不替用户改文本，只把命令交给编辑器
  });

  it("原图空格显示全关时原图侧不标，编辑器侧的标记照旧", async () => {
    const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n";
    await openPage(reference);
    await act(async () => editor.onChange(reference.replace("*", "")));
    expect(scanHints()).toHaveLength(1);
    await act(async () => button("仅显示空格").click());
    expect(scanHints()).toEqual([]);
    expect(editor.hints).toHaveLength(1);
    await act(async () => button("仅显示空格").click());
    expect(scanHints()).toHaveLength(1);
  });

  it("落点不确定的提示：原图侧点击只定位光标，不补 *", async () => {
    const reference = "@1\n\n#甲\n乙乙*乙乙\n#乙\n丙\n";
    await openPage(reference);
    await act(async () => editor.onChange(reference.replace("*", "乙乙")));
    expect(scanHints().map((mark) => mark.dataset.scanHint)).toEqual(["uncertain"]);
    expect(editor.hints![0].insert).toBeUndefined();
    await act(async () => scanHints()[0].click());
    expect(insertText).not.toHaveBeenCalled();
    expect(revealPosition).toHaveBeenLastCalledWith(editor.hints![0].pos);
  });
});
