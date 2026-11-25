// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ScanRingLayer } from "../src/components/dataset/ScanRingLayer";
import type { RingHint } from "../src/components/dataset/circled-labels";
import type { ScanGrid } from "../src/components/dataset/scan-grid";

const grid: ScanGrid = {
  width: 1000, height: 1500, bands: [[760, 150, 880, 1350], [640, 150, 760, 1350]], blank_cells: [], large_rows: [], centered_rows: [],
};
const hints: RingHint[] = [
  { ring: { band: 0, x: 820, y: 270, r: 48, row: 2, label: "增" }, stack: 0, done: false, insertAt: 10, insert: "#(增)", certain: true, head: "甲", typed: null },
  { ring: { band: 0, x: 820, y: 870, r: 48, row: 12, label: null }, stack: 0, done: false, insertAt: 30, insert: "#()", certain: false, head: null, typed: null },
  { ring: { band: 1, x: 700, y: 1500 - 100, r: 48, row: 22, label: "二十一" }, stack: 0, done: true, insertAt: null, insert: "#(二十一)", certain: true, head: "丁", typed: "二十一" },
];
const marks = (container: HTMLElement) => [...container.querySelectorAll<HTMLElement>("[data-scan-ring]")];

describe("原图侧圈注层", () => {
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

  it("未录的圈是带标签的按钮：确定实心、不确定虚框；已录的是不可点的淡色描边", async () => {
    await act(async () => root.render(createElement(ScanRingLayer, { grid, hints, onHint: () => {}, onDismiss: () => {} })));
    const [a, b, c] = marks(container);
    expect([a, b, c].map((mark) => mark.dataset.scanRing)).toEqual(["pending", "uncertain", "done"]);
    expect([a, b, c].map((mark) => mark.className)).toEqual(["scan-ring scan-ring-pending", "scan-ring scan-ring-pending scan-ring-uncertain", "scan-ring scan-ring-done"]);
    expect([a.tagName, b.tagName, c.tagName]).toEqual(["BUTTON", "BUTTON", "SPAN"]);
    expect([a.textContent, b.textContent, c.textContent]).toEqual(["增", "?", ""]);
    expect(b.hasAttribute("data-long")).toBe(false);
    // 位置与大小：圆心、半径换算成所属大列内的局部比例
    const pct = (value: string) => parseFloat(value);
    expect([pct(a.style.left), pct(a.style.top), pct(a.style.width), pct(a.style.height)]).toEqual([
      (820 - 48 - 760) / 120 * 100, (270 - 48 - 150) / 1200 * 100, 96 / 120 * 100, 96 / 1200 * 100,
    ].map((v) => expect.closeTo(v, 3)));
    const layers = [...container.querySelectorAll<HTMLElement>("[data-scan-rings] > div")];
    expect(layers).toHaveLength(2); // 只有两个大列有圈
    expect(a.parentElement).toBe(b.parentElement);
    expect(c.parentElement).toBe(layers[1]);
    expect(a.title).toContain("原图圈注「增」（右起第1大列 · 第2行上方）");
    expect(a.title).toContain("左键在字头前补 #(增)，右键删除提示");
    expect(b.title).toContain("对应的字头不能确定");
    expect(c.title).toContain("已录入转写");
    expect(a.getAttribute("aria-label")).toBe(a.title);
  });

  it("标签按字头余画推定的圈：环内点线，提示里写明是推定；与余画对不上的仍显示 ?，提示里说明", () => {
    const inferred = hints.map((hint) => (hint === hints[1] ? { ...hint, ring: { ...hint.ring, label: "十八", by: "strokes" as const }, insert: "#(十八)", head: "甲" } : hint));
    container.innerHTML = renderToStaticMarkup(createElement(ScanRingLayer, { grid, hints: inferred, onHint: () => {}, onDismiss: () => {} }));
    const [a, b] = marks(container);
    expect(a.className).not.toContain("scan-ring-inferred");
    expect([b.className, b.dataset.inferred, b.textContent]).toEqual(["scan-ring scan-ring-pending scan-ring-uncertain scan-ring-inferred", "", "十八"]);
    expect(b.title).toContain("标签读不出，按字头「甲」的余画推定");
    const clash = hints.map((hint) => (hint === hints[0] ? { ...hint, ring: { ...hint.ring, label: null, conflict: { label: "九", extra: 12 } }, insert: "#()" } : hint));
    container.innerHTML = renderToStaticMarkup(createElement(ScanRingLayer, { grid, hints: clash, onHint: () => {}, onDismiss: () => {} }));
    expect([marks(container)[0].textContent, marks(container)[0].hasAttribute("data-inferred")]).toEqual(["?", false]);
    expect(marks(container)[0].title).toContain("模板读作「九」，其下字头「甲」的余画是 12，两者不一致");
  });

  it("字头的余画还没查到、落点又拿不准的圈显示 ?（虚框），提示里说明先不给数字", () => {
    const withheld = hints.map((hint) => (hint === hints[1]
      ? { ...hint, ring: { ...hint.ring, label: "九" }, withheld: true as const, insert: "#()", caret: hint.insertAt! + 2 }
      : hint));
    container.innerHTML = renderToStaticMarkup(createElement(ScanRingLayer, { grid, hints: withheld, onHint: () => {}, onDismiss: () => {} }));
    const [a, b] = marks(container);
    expect([a.textContent, b.textContent, b.dataset.scanRing, b.className]).toEqual(["增", "?", "uncertain", "scan-ring scan-ring-pending scan-ring-uncertain"]);
    expect(b.title).toContain("字头的余画还没查到，先不给数字");
  });

  it("三个字以上的标签缩小字号", () => {
    const long = hints.map((hint) => ({ ...hint, ring: { ...hint.ring, label: hint.ring.label === null ? null : "二十一" } }));
    container.innerHTML = renderToStaticMarkup(createElement(ScanRingLayer, { grid, hints: long, onHint: () => {}, onDismiss: () => {} }));
    expect(marks(container).map((mark) => mark.hasAttribute("data-long"))).toEqual([true, false, false]);
    expect(marks(container)[0].textContent).toBe("二十一");
  });

  it("外层不拦截鼠标，只有未录的圈可点；没有圈时什么都不渲染", async () => {
    container.innerHTML = renderToStaticMarkup(createElement(ScanRingLayer, { grid, hints: hints.slice(0, 1), onHint: () => {}, onDismiss: () => {} }));
    expect(container.firstElementChild!.className).toContain("pointer-events-none");
    expect(container.querySelectorAll("[data-scan-band], [data-scan-blank], [data-scan-hint]")).toHaveLength(0);
    await act(async () => root.render(createElement(ScanRingLayer, { grid, hints: [], onHint: () => {}, onDismiss: () => {} })));
    expect(container.querySelector("[data-scan-rings]")).toBeNull();
  });

  it("左键把对应的圈交给调用方补上", async () => {
    const onHint = vi.fn();
    await act(async () => root.render(createElement(ScanRingLayer, { grid, hints, onHint, onDismiss: () => {} })));
    await act(async () => marks(container)[1].click());
    expect(onHint.mock.calls).toEqual([[hints[1]]]);
  });

  it("右键：把提示交给调用方删除，不弹系统菜单，也不触发左键的补上", async () => {
    const onHint = vi.fn(), onDismiss = vi.fn();
    await act(async () => root.render(createElement(ScanRingLayer, { grid, hints, onHint, onDismiss })));
    let menuAllowed = true;
    await act(async () => {
      menuAllowed = marks(container)[0].dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2 }));
    });
    expect(menuAllowed).toBe(false);
    expect(onDismiss.mock.calls).toEqual([[hints[0]]]);
    expect(onHint).not.toHaveBeenCalled();
  });
});
