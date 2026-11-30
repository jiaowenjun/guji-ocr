// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ScanHintLayer } from "../src/components/dataset/ScanHintLayer";
import type { MissingStarHint } from "../src/components/dataset/missing-stars";
import type { ScanGrid } from "../src/components/dataset/scan-grid";

const grid: ScanGrid = {
  width: 1000, height: 1500, bands: [[760, 150, 880, 1350], [640, 150, 760, 1350]], blank_cells: [], large_rows: [], centered_rows: [],
};
const hints: MissingStarHint[] = [
  { insertAt: 10, certain: true, rangeEnd: 10, scan: { band: 0, col: 1, row: 7 }, cell: { band: 0, col: 1, row: 6 }, count: 1 },
  { insertAt: 30, certain: false, rangeEnd: 33, scan: { band: 0, col: 0, row: 3 }, cell: { band: 0, col: 0, row: 2 }, count: 1 },
  { insertAt: 50, certain: true, rangeEnd: 50, scan: { band: 1, col: 0, row: 23 }, cell: { band: 1, col: 0, row: 22 }, count: 2 },
];
const buttons = (container: HTMLElement) => [...container.querySelectorAll<HTMLButtonElement>("[data-scan-hint]")];

describe("原图侧缺 * 提示层", () => {
  let container: HTMLDivElement;
  let root: ReturnType<typeof createRoot>;
  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
  });
  afterEach(async () => {
    await act(async () => root.unmount());
    container.remove();
    vi.unstubAllGlobals();
  });

  it("每个提示一个盖在对应空格上的按钮：确定实心、不确定虚框，说明与位置照搬", async () => {
    await act(async () => root.render(createElement(ScanHintLayer, { grid, hints, onHint: () => {}, onDismiss: () => {} })));
    const [a, b, c] = buttons(container);
    expect([a, b, c].map((button) => button.dataset.scanHint)).toEqual(["certain", "uncertain", "certain"]);
    expect([a, b, c].map((button) => button.className)).toEqual([
      "scan-hint-cell", "scan-hint-cell scan-hint-cell-uncertain", "scan-hint-cell",
    ]);
    // 位置：所属大列内的局部比例（col 1 = 右半），大列自身按整图比例定位
    const pct = (value: string) => parseFloat(value);
    expect([a, b, c].map((button) => pct(button.style.left))).toEqual([50, 0, 0]);
    expect([a, b, c].map((button) => pct(button.style.top))).toEqual([7 / 24 * 100, 3 / 24 * 100, 23 / 24 * 100].map((v) => expect.closeTo(v, 3)));
    expect([a, b, c].map((button) => pct(button.style.width))).toEqual([50, 50, 50]);
    expect([a, b, c].map((button) => pct(button.style.height))).toEqual([100 / 24, 100 / 24, 100 / 24].map((v) => expect.closeTo(v, 3)));
    const layers = [...container.querySelectorAll<HTMLElement>("[data-scan-hints] > div")];
    expect(layers).toHaveLength(2); // 只有两个大列有提示
    expect(layers.map((layer) => pct(layer.style.left))).toEqual([76, 64]);
    expect(a.parentElement).toBe(b.parentElement);
    expect(c.parentElement).toBe(layers[1]);
    expect(a.title).toContain("右起第1大列 · 右小列 · 第8行");
    expect(a.title).toContain("左键补上，右键删除提示");
    expect(a.title).toContain("缺 一个"); // count = 1
    expect(c.title).toContain("缺 2 个");
    expect(b.title).toContain("落点在此区间内不能确定");
    expect(b.title).toContain("左键补在区间开头");
    expect(b.title).toContain("右键删除提示");
    expect(b.getAttribute("aria-label")).toBe(b.title);
  });

  it("静态标记：只有提示的大列有层，不画格线也不碰已有的空格元素", () => {
    container.innerHTML = renderToStaticMarkup(createElement(ScanHintLayer, { grid, hints: hints.slice(0, 1), onHint: () => {}, onDismiss: () => {} }));
    expect(container.querySelectorAll("[data-scan-band], [data-scan-blank], .scan-cell-rule")).toHaveLength(0);
    expect(buttons(container)).toHaveLength(1);
    // 外层不拦截鼠标，只有提示格子可点
    expect(container.firstElementChild!.className).toContain("pointer-events-none");
  });

  it("没有提示时什么都不渲染", async () => {
    await act(async () => root.render(createElement(ScanHintLayer, { grid, hints: [], onHint: () => {}, onDismiss: () => {} })));
    expect(container.querySelector("[data-scan-hints]")).toBeNull();
  });

  it("左键把对应的提示交给调用方补上", async () => {
    const onHint = vi.fn();
    await act(async () => root.render(createElement(ScanHintLayer, { grid, hints, onHint, onDismiss: () => {} })));
    await act(async () => buttons(container)[1].click());
    expect(onHint).toHaveBeenCalledTimes(1);
    expect(onHint).toHaveBeenCalledWith(hints[1]);
  });

  it("右键：把提示交给调用方删除，不弹系统菜单，也不触发左键的补上", async () => {
    const onHint = vi.fn(), onDismiss = vi.fn();
    await act(async () => root.render(createElement(ScanHintLayer, { grid, hints, onHint, onDismiss })));
    let menuAllowed = true;
    await act(async () => {
      menuAllowed = buttons(container)[2].dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2 }));
    });
    expect(menuAllowed).toBe(false);
    expect(onDismiss.mock.calls).toEqual([[hints[2]]]);
    expect(onHint).not.toHaveBeenCalled();
  });
});
