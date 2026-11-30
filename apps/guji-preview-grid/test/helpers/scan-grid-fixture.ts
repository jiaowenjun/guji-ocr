import type { ScanGrid, ScanRing } from "../../src/components/dataset/scan-grid";
import type { L3Page } from "../../src/ir/layout3";
import type { IRDocument } from "../../src/ir/types";
import { act } from "react";

/** jsdom does not decode images. Complete the browser load with the fixture dimensions. */
export async function loadScanImages(container: ParentNode) {
  await act(async () => {
    for (const img of container.querySelectorAll<HTMLImageElement>('img[src^="/dataset/scan-image/"]')) {
      Object.defineProperties(img, {
        naturalWidth: { configurable: true, value: 1130 },
        naturalHeight: { configurable: true, value: 1679 },
      });
      img.dispatchEvent(new Event("load"));
    }
  });
}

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
  return { source: { requested: "original", kind: "original", fallback_reason: null }, width: 1130, height: 1679, bands, blank_cells, large_rows, centered_rows };
}

/** reference 页里每个圈注在原图上的圈：圆心在大列中轴、所在大字格两行的行界上，半径 0.8 格。
 *  labels 按大列序号改写读出的标签（null = 读不出），用来模拟识别结果与转写不一致。 */
export function ringsFor(doc: IRDocument, page: L3Page, labels: Record<number, string | null> = {}): ScanRing[] {
  const circled = new Set(doc.overlays.filter((overlay) => overlay.kind === "circle").map((overlay) => overlay.target));
  const rings: ScanRing[] = [];
  page.bands.forEach((band, bi) => {
    const [x1, y1, x2, y2] = [1000 - (bi + 1) * 120, 168 + bi, 1000 - bi * 120, 1564 + bi];
    const rowHeight = (y2 - y1) / 24;
    for (const item of band.items) {
      if (item.kind !== "large" || !circled.has(item.elId)) continue;
      const row = item.r + 1;
      rings.push({ band: bi, x: (x1 + x2) / 2, y: y1 + row * rowHeight, r: ((x2 - x1) / 2 + rowHeight) / 2 * .8, row,
        label: bi in labels ? labels[bi] : item.text });
    }
  });
  return rings;
}
