import type { ScanGrid } from "../../src/components/dataset/scan-grid";
import type { L3Page } from "../../src/ir/layout3";

/** 与给定页面完全一致的原图网格，模拟检测器的报告：占位与没有文字的小格 → 空格，大字／居中标签 → 锚点行，
 *  其余有文字的小格视为有墨。ink 额外指定报为有墨的格子（如落在锚点行之外的圈注）。 */
export function gridFor(page: L3Page, ink: Array<[band: number, col: number, row: number]> = []): ScanGrid {
  const large_rows: number[][] = [], centered_rows: number[][] = [], blank_cells: ScanGrid["blank_cells"] = [];
  const bands = Array.from({ length: 8 }, (_, i) => [1000 - (i + 1) * 120, 168 + i, 1000 - i * 120, 1564 + i]);
  for (let bi = 0; bi < 8; bi++) {
    const large: number[] = [], centered: number[] = [], inkCells = new Set(ink.filter(([b]) => b === bi).map(([, c, r]) => `${c}:${r}`));
    const text = new Map<string, string>();
    for (const item of page.bands[bi]?.items ?? []) {
      const height = item.kind === "large" ? page.config.largeRows : item.cells.length;
      if (item.kind === "large") for (let r = item.r; r < item.r + height; r++) large.push(r);
      else if (item.halfShift) for (let r = item.r; r < item.r + height; r++) centered.push(r);
      else item.cells.forEach((ch, k) => text.set(`${item.c}:${item.r + k}`, ch));
    }
    for (let col = 0; col < 2; col++) for (let row = 0; row < page.config.rowCap; row++) {
      const key = `${col}:${row}`, ch = text.get(key);
      if (ch === undefined ? !inkCells.has(key) : !ch.trim()) blank_cells.push({ band: bi, col, row });
    }
    large_rows.push(large);
    centered_rows.push(centered);
  }
  return { width: 1130, height: 1679, bands, blank_cells, large_rows, centered_rows };
}
