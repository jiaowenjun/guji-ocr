// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MatrixPages, type CellHint } from "../src/components/matrix/MatrixPages";
import { parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";

const doc = parseKangxiDocument("@1\n\n#甲\n乙乙乙*又乙乙乙\n");
const page = layout3(doc)[0];
const hints: CellHint[] = [
  { key: "0:1:5", title: "原图此格为空—— 左键补上，右键删除提示", colStart: 15, colEnd: 16, rowStart: 5, rowEnd: 6 },
  { key: "0:0:3", title: "落点在此区间内不能确定—— 左键补在区间开头，右键删除提示", uncertain: true, colStart: 14, colEnd: 15, rowStart: 3, rowEnd: 4 },
];
const buttons = (root: HTMLElement) => [...root.querySelectorAll<HTMLButtonElement>("[data-cell-hint]")];
const props = { pages: [page], overlays: doc.overlays, rules: false };

describe("渲染图的可点击字格提示（MatrixPages 的 cellHints）", () => {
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

  it("每个提示一个盖在对应字格上的按钮：确定的实心、不确定的浅色虚框，说明照搬；画在正文之后", () => {
    container.innerHTML = renderToStaticMarkup(createElement(MatrixPages, { ...props, cellHints: new Map([[page, hints]]) }));
    const [a, b] = buttons(container);
    expect([a, b].map((button) => button.dataset.cellHint)).toEqual(["certain", "uncertain"]);
    expect([a, b].map((button) => button.className)).toEqual(["m-cell-hint", "m-cell-hint m-cell-hint-uncertain"]);
    // 位置：版框小格坐标（左上起算）→ 外层网格轨道
    expect([a, b].map((button) => button.style.gridColumn)).toEqual(["16 / 17", "15 / 16"]);
    expect([a, b].map((button) => button.style.gridRow)).toEqual(["6 / 7", "4 / 5"]);
    expect([a.dataset.cellHintKey, b.dataset.cellHintKey]).toEqual(["0:1:5", "0:0:3"]);
    expect([a.title, b.title]).toEqual([hints[0].title, hints[1].title]);
    expect([a.getAttribute("aria-label"), b.getAttribute("aria-label")]).toEqual([hints[0].title, hints[1].title]);
    // 压在正文之上；不碰空格对照
    const lines = container.querySelector(".m-lines")!;
    expect(lines.querySelector(".m-content")!.nextElementSibling).toBe(a);
    expect(lines.lastElementChild).toBe(b);
    expect(container.querySelectorAll("[data-render-blank]")).toHaveLength(0);
  });

  it("缺 * 的预览（star）：标记里有 *，每格一个；多出一圈 m-cell-hint-star，不确定的再叠浅色虚框", () => {
    const one: CellHint = { key: "0:1:5", title: "原图此格为空，转写缺 一个 *—— 左键补上，右键删除提示", star: 1, colStart: 15, colEnd: 16, rowStart: 5, rowEnd: 6 };
    const two: CellHint = { ...one, key: "0:1:6", title: "转写缺 2 个 *", star: 2, uncertain: true, rowStart: 6, rowEnd: 8 };
    container.innerHTML = renderToStaticMarkup(createElement(MatrixPages, { ...props, cellHints: new Map([[page, [one, two]]]) }));
    const [a, b] = buttons(container);
    expect([a, b].map((button) => [button.dataset.cellHintStar, button.className, button.style.gridColumn, button.style.gridRow])).toEqual([
      ["", "m-cell-hint m-cell-hint-star", "16 / 17", "6 / 7"],
      ["", "m-cell-hint m-cell-hint-star m-cell-hint-uncertain", "16 / 17", "7 / 9"],
    ]);
    // * 是装饰，读屏只读按钮的说明
    expect([...a.children].map((child) => [child.textContent, child.getAttribute("aria-hidden")])).toEqual([["*", "true"]]);
    expect([...b.children].map((child) => child.textContent)).toEqual(["*", "*"]);
    expect([a.title, a.getAttribute("aria-label")]).toEqual([one.title, one.title]);
  });

  it("没有提示时没有按钮", async () => {
    await act(async () => root.render(createElement(MatrixPages, props)));
    expect(buttons(container)).toEqual([]);
  });

  it("带标签的提示（圈注预览）：环画在标记里、多一圈 m-cell-hint-ring；多字的标签与合字一样纵向叠放", () => {
    const ring: CellHint = {
      key: "ring:0:940:226", title: "原图圈注「九」（右起第1大列 · 第1行上方）—— 转写未录，左键在字头前补 #(九)，右键删除提示",
      label: "九", colStart: 14, colEnd: 16, rowStart: 0, rowEnd: 2,
    };
    const twelve: CellHint = { ...ring, key: "ring:1:820:227", title: "落点在此不能确定", label: "十二", uncertain: true, colStart: 12, colEnd: 14 };
    container.innerHTML = renderToStaticMarkup(createElement(MatrixPages, { ...props, cellHints: new Map([[page, [...hints, ring, twelve]]]) }));
    const [a, b, c, d] = buttons(container);
    // 缺 * 的标记没有字面，也没有环
    expect([a.textContent, b.textContent, a.hasAttribute("data-cell-hint-ring")]).toEqual(["", "", false]);
    expect([c, d].map((button) => [button.dataset.cellHint, button.dataset.cellHintRing, button.className, button.style.gridColumn, button.style.gridRow, button.title])).toEqual([
      ["certain", "", "m-cell-hint m-cell-hint-ring", "15 / 17", "1 / 3", ring.title],
      ["uncertain", "", "m-cell-hint m-cell-hint-ring m-cell-hint-uncertain", "13 / 15", "1 / 3", twelve.title],
    ]);
    expect(c.querySelector(".m-ring-hint")?.textContent).toBe("九");
    expect(c.querySelector(".stack")).toBeNull();
    const stack = d.querySelector<HTMLElement>(".m-ring-hint .stack")!;
    expect(stack.textContent).toBe("十二");
    expect(stack.style.getPropertyValue("--guji-stack")).toBe("0.5");
    // 环只是标记里的装饰：读屏只读按钮的说明
    expect(c.querySelector(".m-ring-hint")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("左键：把提示交给 onCellHint，不触发大列的单击定位", async () => {
    const onCellHint = vi.fn(), onBandClick = vi.fn();
    await act(async () => root.render(createElement(MatrixPages, { ...props, cellHints: new Map([[page, hints]]), onCellHint, onBandClick })));
    await act(async () => buttons(container)[0].click());
    expect(onCellHint.mock.calls).toEqual([["0:1:5"]]);
    expect(onBandClick).not.toHaveBeenCalled();
  });

  it("右键：把提示交给 onCellHintDismiss，不弹系统菜单，也不触发左键动作", async () => {
    const onCellHint = vi.fn(), onCellHintDismiss = vi.fn(), onBandClick = vi.fn();
    await act(async () => root.render(createElement(MatrixPages, { ...props, cellHints: new Map([[page, hints]]), onCellHint, onCellHintDismiss, onBandClick })));
    let menuAllowed = true;
    await act(async () => {
      menuAllowed = buttons(container)[1].dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2 }));
    });
    expect(menuAllowed).toBe(false);
    expect(onCellHintDismiss.mock.calls).toEqual([["0:0:3"]]);
    expect(onCellHint).not.toHaveBeenCalled();
    expect(onBandClick).not.toHaveBeenCalled();
  });
});
