// 缺 * 提示 → 渲染图（矩阵）上的字格。对齐给出的是「缺的 * 应插在哪个字格之前」（大列内坐标），
// 这里换算成版框小格坐标，与空格对照同一坐标系。纯函数。
import type { L3Page } from "@/ir/layout3";
import { getPageFrame } from "@/ir/page-frame";
import type { CellHint } from "@/components/matrix/MatrixPages";
import { cellKey, hintTitle, type MissingStarHint } from "./missing-stars";

/** 落点字格 → 版框小格（页面左到右、上到下，从 0 起）；越出版框的不画 */
export function starCellHints(page: L3Page, hints: readonly MissingStarHint[]): CellHint[] {
  const { cols, rows, colOffset } = getPageFrame(page);
  const out: CellHint[] = [];
  for (const hint of hints) {
    const band = page.colStarts[hint.cell.band];
    if (band === undefined) continue; // 页面上没有这一大列
    const left = band + colOffset + hint.cell.col;
    const colStart = Math.max(0, left), colEnd = Math.min(cols, left + 1);
    const rowStart = Math.max(0, hint.cell.row), rowEnd = Math.min(rows, hint.cell.row + 1);
    if (colStart >= colEnd || rowStart >= rowEnd) continue;
    out.push({ key: cellKey(hint.scan), title: hintTitle(hint), uncertain: !hint.certain, colStart, colEnd, rowStart, rowEnd });
  }
  return out;
}
