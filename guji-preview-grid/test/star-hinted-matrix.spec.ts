// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { StarHintedMatrix } from "../src/components/dataset/StarHintedMatrix";
import { starCellHints } from "../src/components/dataset/star-cell-hints";
import { findMissingStars, hintTitle, type MissingStarHint } from "../src/components/dataset/missing-stars";
import { parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";
import { gridFor } from "./helpers/scan-grid-fixture";

// 多余提示的开关与 OCR 取数与这里无关
vi.mock("../src/hooks/use-ocr-extra-hint", () => ({ useOcrExtraHint: () => false }));

// 原图（reference）在右小列第 6 格有一个分隔圈；转写把它漏了
const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n";
const edited = reference.replace("*", "");
const page = layout3(parseKangxiDocument(edited))[0];
const [hint, ...rest] = findMissingStars(parseKangxiDocument(edited), page, gridFor(layout3(parseKangxiDocument(reference))[0]), edited);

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

  it("落点字格指向 * 应插在其前的那个字：渲染页上「又」所在的格", () => {
    expect(rest).toEqual([]);
    expect(hint.cell).toEqual({ band: 0, col: 1, row: 5 });
    expect(hint.insertAt).toBe(edited.indexOf("又"));
    const item = page.bands[hint.cell.band].items.find((it) => it.kind === "run" && it.c === hint.cell.col);
    if (item?.kind !== "run") throw new Error("落点不在小字条目上");
    expect(item.cells[hint.cell.row - item.r]).toBe("又");
  });

  it("starCellHints：大列内坐标换算成版框小格（正文靠右对齐）；说明照搬，不确定的标出；画不下的不画", () => {
    // 短页只有右边一条大列：它从版框第 15 列开始，右小列是第 16 列
    expect(page.totalCols).toBe(2);
    expect(starCellHints(page, [hint])).toEqual([
      { key: "0:1:5", title: hintTitle(hint), uncertain: false, colStart: 15, colEnd: 16, rowStart: 5, rowEnd: 6 },
    ]);
    // $ 强制换列才有第二条大列（新字头默认接在前一条文字后面）。正文坐标从左起：band 0 是最右的大列；
    // 版框 16 列、正文靠右，第二条大列的左小列落在第 13 列
    const two = layout3(parseKangxiDocument("@1\n\n#甲\n乙乙$\n#乙\n丙丙\n"))[0];
    expect(two.colStarts).toEqual([2, 0]);
    const elsewhere: MissingStarHint = { ...hint, certain: false, cell: { band: 1, col: 0, row: 2 }, scan: { band: 1, col: 1, row: 2 } };
    expect(starCellHints(two, [elsewhere])).toEqual([
      { key: "1:1:2", title: hintTitle(elsewhere), uncertain: true, colStart: 12, colEnd: 13, rowStart: 2, rowEnd: 3 },
    ]);
    // 越出版框的行、页面上没有的大列：不画
    expect(starCellHints(page, [{ ...hint, cell: { band: 0, col: 1, row: 24 } }, { ...hint, cell: { band: 5, col: 0, row: 5 } }])).toEqual([]);
  });

  it("组件：左键把对应的提示交给 onStarHint，右键交给 onStarDismiss", async () => {
    const onStarHint = vi.fn(), onStarDismiss = vi.fn();
    await act(async () => root.render(createElement(StarHintedMatrix, {
      pages: [page], overlays: [], rules: false, starHints: [hint], onStarHint, onStarDismiss,
    })));
    expect(buttons(container)).toHaveLength(1);
    expect(buttons(container)[0].title).toBe(hintTitle(hint));
    await act(async () => buttons(container)[0].click());
    expect(onStarHint.mock.calls).toEqual([[hint]]);
    expect(onStarDismiss).not.toHaveBeenCalled();
    await act(async () => buttons(container)[0].dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2 })));
    expect(onStarDismiss.mock.calls).toEqual([[hint]]);
    expect(onStarHint).toHaveBeenCalledTimes(1);
  });

  it("没有提示时渲染图上没有标记", async () => {
    await act(async () => root.render(createElement(StarHintedMatrix, {
      pages: [page], overlays: [], rules: false, starHints: [], onStarHint: () => {}, onStarDismiss: () => {},
    })));
    expect(buttons(container)).toEqual([]);
    expect(container.querySelectorAll(".m-cell")).toHaveLength(7); // 正文照常渲染
  });
});
