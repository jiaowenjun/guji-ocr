// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { StarHintedMatrix } from "../src/components/dataset/StarHintedMatrix";
import { findMissingStars, hintTitle, type MissingStarHint } from "../src/components/dataset/missing-stars";
import { starCells, starPreview } from "../src/components/dataset/ring-previews";
import { parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";
import { gridFor } from "./helpers/scan-grid-fixture";

const laid = (source: string) => layout3(parseKangxiDocument(source))[0];
// 原图（reference）在右小列第 6 格有一个分隔圈；转写把它漏了
const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n";
const edited = reference.replace("*", "");
const page = laid(edited);
const [hint, ...rest] = findMissingStars(parseKangxiDocument(edited), page, gridFor(laid(reference)), edited);

/** 渲染图排的页面：把缺的 * 补上之后排出来的，连同 * 自己的格 */
function withStar(text: string, hints: readonly MissingStarHint[]) {
  const preview = starPreview(text, hints)!;
  const doc = parseKangxiDocument(preview.text);
  const shown = layout3(doc)[0];
  return { doc, page: shown, cells: starCells(preview, shown, doc) };
}
const smallCells = (of: ReturnType<typeof laid>, band: number, col: number) =>
  of.bands[band].items.filter((item) => item.kind === "run" && item.c === col).flatMap((item) => item.cells);

const buttons = (container: HTMLElement) => [...container.querySelectorAll<HTMLButtonElement>("[data-cell-hint]")];

describe("渲染图的缺 * 提示", () => {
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

  it("对齐给出的是「缺的 * 应插在哪个字格之前」：渲染当前文本时「又」所在的格", () => {
    expect(rest).toEqual([]);
    expect(hint.cell).toEqual({ band: 0, col: 1, row: 5 });
    expect(hint.insertAt).toBe(edited.indexOf("又"));
    const item = page.bands[hint.cell.band].items.find((it) => it.kind === "run" && it.c === hint.cell.col);
    if (item?.kind !== "run") throw new Error("落点不在小字条目上");
    expect(item.cells[hint.cell.row - item.r]).toBe("又");
  });

  it("渲染图按补上 * 之后排：* 自己占右小列第 6 格，后面的字各下移一格，与原图那份转写的版式一模一样", () => {
    const shown = withStar(edited, [hint]);
    expect(shown.cells).toEqual([{ key: "0:1:5", title: hintTitle(hint), uncertain: false, star: 1, colStart: 15, colEnd: 16, rowStart: 5, rowEnd: 6 }]);
    // 短页只有右边一条大列：它从版框第 15 列开始，右小列是第 16 列
    expect([shown.page.totalCols, ...shown.page.colStarts]).toEqual([2, 0]);
    const columns = (of: ReturnType<typeof laid>) => [smallCells(of, 0, 1), smallCells(of, 0, 0)];
    // 8 个字均分两小列：右小列 乙乙乙 之后是 * 自己的一格，「又」在左小列顶上——与把 * 真补进去（原图那份）时一模一样
    expect(columns(shown.page)).toEqual([["乙", "乙", "乙", " "], ["又", "乙", "乙", "乙"]]);
    expect(columns(shown.page)).toEqual(columns(laid(reference)));
    // 当前文本只有 7 个字：「又」排在右小列第 4 格，没有给它前面的 * 留位；补上 * 后它被挤到左小列顶上
    expect(columns(page)).toEqual([["乙", "乙", "乙", "又"], ["乙", "乙", "乙"]]);
  });

  it("格跟着大列走（正文靠右）：$ 强制换列后，第 2 大列的右小列是版框第 14 列", () => {
    const text = "@1\n\n#甲\n乙乙$\n#丁\n丙丙又丙丙\n";
    const [second] = findMissingStars(parseKangxiDocument(text), laid(text), gridFor(laid(text.replace("又", "*又"))), text);
    expect(second.cell).toEqual({ band: 1, col: 1, row: 4 });
    expect(withStar(text, [second]).cells).toEqual([{ key: "1:1:4", title: hintTitle(second), uncertain: false, star: 1, colStart: 13, colEnd: 14, rowStart: 4, rowEnd: 5 }]);
  });

  it("组件：标记盖在 * 自己的那一格上，格里的 * 就是补上之后的样子；左键交给 onStarHint，右键交给 onStarDismiss", async () => {
    const onStarHint = vi.fn(), onStarDismiss = vi.fn();
    const shown = withStar(edited, [hint]);
    await act(async () => root.render(createElement(StarHintedMatrix, {
      pages: [shown.page], overlays: shown.doc.overlays, rules: false, starHints: [hint], starCells: shown.cells, onStarHint, onStarDismiss,
    })));
    expect(buttons(container)).toHaveLength(1);
    const [mark] = buttons(container);
    expect([mark.dataset.cellHint, mark.dataset.cellHintStar, mark.className, mark.textContent]).toEqual(["certain", "", "m-cell-hint m-cell-hint-star", "*"]);
    // 位置：版框第 16 列第 6 行
    expect([mark.style.gridColumn, mark.style.gridRow]).toEqual(["16 / 17", "6 / 7"]);
    expect([mark.title, mark.getAttribute("aria-label")]).toEqual([hintTitle(hint), hintTitle(hint)]);
    // * 不读屏（按钮的说明已经说了）；正文照常渲染，「又」在 * 的下一格
    expect(mark.querySelector("[aria-hidden]")?.textContent).toBe("*");
    expect([...container.querySelectorAll(".m-cell")].map((cell) => cell.textContent)).toEqual(["乙", "乙", "乙", " ", "又", "乙", "乙", "乙"]);
    await act(async () => mark.click());
    expect(onStarHint.mock.calls).toEqual([[hint]]);
    expect(onStarDismiss).not.toHaveBeenCalled();
    await act(async () => mark.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2 })));
    expect(onStarDismiss.mock.calls).toEqual([[hint]]);
    expect(onStarHint).toHaveBeenCalledTimes(1);
  });

  it("落点不确定的：浅色虚框，照样盖在 * 自己的格上；缺两个的盖两格、每格一个 *", async () => {
    const vague = { ...hint, certain: false }, pair = { ...hint, count: 2 };
    const shown = withStar(edited, [vague]);
    await act(async () => root.render(createElement(StarHintedMatrix, {
      pages: [shown.page], overlays: shown.doc.overlays, rules: false, starHints: [vague], starCells: shown.cells, onStarHint() {}, onStarDismiss() {},
    })));
    expect(buttons(container)[0].className).toBe("m-cell-hint m-cell-hint-star m-cell-hint-uncertain");
    const twice = withStar(edited, [pair]);
    await act(async () => root.render(createElement(StarHintedMatrix, {
      pages: [twice.page], overlays: twice.doc.overlays, rules: false, starHints: [pair], starCells: twice.cells, onStarHint() {}, onStarDismiss() {},
    })));
    expect(buttons(container).map((mark) => [mark.textContent, mark.style.gridRow])).toEqual([["**", "6 / 8"]]);
    expect([...container.querySelectorAll(".m-cell")].map((cell) => cell.textContent)).toEqual(["乙", "乙", "乙", " ", " ", "又", "乙", "乙", "乙"]);
  });

  it("没有提示时渲染图上没有标记", async () => {
    await act(async () => root.render(createElement(StarHintedMatrix, {
      pages: [page], overlays: [], rules: false, starHints: [], starCells: [], onStarHint() {}, onStarDismiss() {},
    })));
    expect(buttons(container)).toEqual([]);
    expect(container.querySelectorAll(".m-cell")).toHaveLength(7); // 正文照常渲染
  });
});
