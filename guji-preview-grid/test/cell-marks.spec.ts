// @vitest-environment jsdom
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MatrixPages, type CellMark } from "../src/components/matrix/MatrixPages";
import { parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";

const doc = parseKangxiDocument("@1\n\n#甲\n乙乙乙乙乙乙乙乙丁\n");
const page = layout3(doc)[0];

function render(marks?: readonly CellMark[]) {
  const root = document.createElement("div");
  root.innerHTML = renderToStaticMarkup(createElement(MatrixPages, {
    pages: [page], overlays: doc.overlays, rules: false, marks: marks ? new Map([[page, marks]]) : undefined,
  }));
  return root;
}
const note = "OCR 无此段（4 字）：乙乙乙乙。";

describe("渲染图的小格色块（可疑额外内容提示）", () => {
  it("按页面小格坐标落到版框轨道上，自身不接收鼠标", () => {
    const root = render([{ colStart: 15, colEnd: 16, rowStart: 2, rowEnd: 6, note }, { colStart: 14, colEnd: 15, rowStart: 0, rowEnd: 2, note: "另一段的说明" }]);
    const marks = [...root.querySelectorAll<HTMLElement>(".m-cell-mark")];
    expect(marks.map((m) => [m.style.gridColumn, m.style.gridRow])).toEqual([["16 / 17", "3 / 7"], ["15 / 16", "1 / 3"]]);
    expect(marks.every((m) => m.getAttribute("aria-hidden") === "true")).toBe(true);
    // 色块先于格线与正文，压在纸面之上、文字之下
    const lines = root.querySelector(".m-lines")!;
    expect(lines.firstElementChild?.classList.contains("m-cell-mark")).toBe(true);
    expect(lines.lastElementChild?.classList.contains("m-content")).toBe(true);
  });

  it("说明挂到色块所在大列的悬停提示上；同一列里几块共用一条说明时只出现一次", () => {
    const root = render([{ colStart: 15, colEnd: 16, rowStart: 2, rowEnd: 6, note }, { colStart: 15, colEnd: 16, rowStart: 6, rowEnd: 10, note }, { colStart: 14, colEnd: 15, rowStart: 0, rowEnd: 2, note: "另一段的说明" }]);
    expect(root.querySelector(".m-band")?.getAttribute("title")).toBe(`${note}；另一段的说明`);
  });

  it("没有色块时大列没有悬停提示", () => {
    expect(render().querySelector(".m-cell-mark")).toBeNull();
    expect(render().querySelector(".m-band")?.getAttribute("title")).toBeNull();
  });
});
