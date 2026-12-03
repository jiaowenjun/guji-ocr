import { getItemBounds } from "@/ir/layout-geometry";
import { getPageFrame } from "@/ir/page-frame";
import { indexLayout, locateCell } from "@/ir/projection";
import type { CharHighlight } from "@/ir/types";
import type { L3Page } from "@/ir/layout3";

export type ScanBandBox = [number, number, number, number];
export type FrameStrategy = "rules" | "yolo" | "yolo-rules";
/** 原图识别出的圈注（字头上方的带圈序号／增）：细笔画正圆，圆心在大列中轴的行界上。 */
export interface ScanRing {
  /** 所在大列，从右数（0 = 最右），与 bands 同序 */
  band: number;
  /** 圆心与半径，原图像素 */
  x: number;
  y: number;
  r: number;
  /** 圆心所在的行界：3 = 第 3、4 行之间（行号从 0 数），圈占这两行 */
  row: number;
  /** 与已标注的圈注裁片最相近的标签；null = 读不出或不在已知标签里 */
  label: string | null;
  /** 读不出时，圈内的字与各个已知标签的最高相似度（0.72 才算读出）。只有读不出的圈带 */
  scores?: Record<string, number>;
  /** 以下两项由前端融合字头余画时加上（ring-strokes.ts），不来自后端。
   *  by：模板读不出，标签是推定的——strokes 按所标字头的余画，stack 按叠放次序（叠在数字下面的圈是增） */
  by?: "strokes" | "stack";
  /** 模板读出的数字与其下字头的余画不一致：两者必有一错，label 留空（null）交给读者 */
  conflict?: { label: string; extra: number };
}
export interface ScanGrid {
  source?: { requested: "site" | "original"; kind: "site" | "original"; fallback_reason: string | null };
  /** 无小字页（空白页、衬纸、封面、部封面）：服务端已归类，没有大列可画，也不是识别失败。 */
  kind?: "no_small_text";
  reason?: string;
  frame?: {
    quad: Array<[number, number]>;
    provider: string;
    confidence: number | null;
    boundary_policy: string;
    diagnostics: { fallback_used?: boolean; needs_review?: boolean };
  };
  width: number;
  height: number;
  /** 八个大列，从右到左；每列独立拟合纵向起点与行距。 */
  bands: ScanBandBox[];
  /** 原图墨迹识别的空白小格；col 从左到右，row 从上到下，均从 0 开始。 */
  blank_cells: Array<{ band: number; col: number; row: number }>;
  /** 各大列的大字所在行、居中小字（古文标签）所在行；只来自原图墨迹。旧缓存与测试桩可缺省。 */
  large_rows?: number[][];
  centered_rows?: number[][];
  /** 原图里的圈注，按阅读序。旧缓存与测试桩可缺省。 */
  rings?: ScanRing[];
}

/** 双向比较固定版框内的空格：两侧都空为匹配，仅一侧空为不匹配。
 *  坐标统一为页面左到右、上到下，两侧都有字的小格不高亮。
 *  大字（包括显式大字空位）不拆成四个空格；半格居中的墨字占用所有相交格。
 *  未排字区域同样参与比较，原图裁切或未成功定位的格子保留未知。 */
export function compareBlankCells(page: L3Page, scan: ScanGrid) {
  const { cols, rows, colOffset } = getPageFrame(page);
  if (cols !== 16 || rows !== 24 || page.config.largeCols !== 2 || page.config.largeRows !== 2) return [];
  const occupancy = Array.from({ length: cols }, () => Array<"blank" | "text" | "large">(rows).fill("blank"));
  page.bands.forEach((band, bi) => {
    for (const item of band.items) {
      const bounds = getItemBounds(item, page.config);
      const left = page.colStarts[bi] + colOffset + bounds.x;
      const texts = item.kind === "large" ? [item.text] : item.cells;
      texts.forEach((text, i) => {
        if (item.kind !== "large" && !text.trim()) return;
        const top = bounds.y + i;
        const bottom = top + (item.kind === "large" ? bounds.height : 1);
        for (let x = Math.max(0, Math.floor(left)); x < Math.min(cols, Math.ceil(left + bounds.width)); x++) {
          for (let y = Math.max(0, top); y < Math.min(rows, bottom); y++) {
            if (occupancy[x][y] !== "large") occupancy[x][y] = item.kind === "large" ? "large" : "text";
          }
        }
      });
    }
  });
  const blanks = new Set(scan.blank_cells.map(({ band, col, row }) => `${band}:${col}:${row}`));
  const result: Array<{ col: number; row: number; match: boolean }> = [];
  for (let col = 0; col < cols; col++) {
    const band = 7 - Math.floor(col / 2), localCol = col % 2;
    const box = scan.bands[band];
    if (!box) continue;
    const [left, top, right, bottom] = box;
    const cw = (right - left) / 2, ch = (bottom - top) / rows;
    for (let row = 0; row < rows; row++) {
      if (occupancy[col][row] === "large") continue;
      const renderBlank = occupancy[col][row] === "blank";
      const scanBlank = blanks.has(`${band}:${localCol}:${row}`);
      if (!renderBlank && !scanBlank) continue;
      const x1 = left + localCol * cw, y1 = top + row * ch;
      const x2 = x1 + cw, y2 = y1 + ch;
      // 与扫描空格识别一致：图像外／退化的小格不能判为不匹配。
      if (!(0 <= x1 && x1 < x2 && x2 <= scan.width && 0 <= y1 && y1 < y2 && y2 <= scan.height)) continue;
      if (Math.floor(x2 - cw * .16) - Math.ceil(x1 + cw * .16) < 4 ||
          Math.floor(y2 - ch * .16) - Math.ceil(y1 + ch * .16) < 4) continue;
      result.push({ col, row, match: renderBlank && scanBlank });
    }
  }
  return result;
}

/** 页面小格坐标矩形（起点含跨度，端点为开区间；col/row 均从左上、从 0 开始）。 */
export interface PageCellRect {
  colStart: number;
  colEnd: number;
  rowStart: number;
  rowEnd: number;
}

/** 光标联动：光标前一字符的字格 → 页面小格矩形，映射到原图大列时同格同位。
 *  与 compareBlankCells 同一占格口径（半格居中拆进两侧相交列，越版框部分裁掉）；
 *  null = 光标不在字格上（含大字 elId 不在本页、版式外的字）。 */
export function activeCellRect(page: L3Page, char: CharHighlight | null | undefined): PageCellRect | null {
  if (!char) return null;
  const { cols, rows, colOffset } = getPageFrame(page);
  if (char.kind === "large") {
    for (const [bi, band] of page.bands.entries()) {
      const item = band.items.find((it) => it.kind === "large" && it.elId === char.elId);
      if (item?.kind === "large") {
        return clampCellRect(page.colStarts[bi] + colOffset + item.c, item.r, page.config.largeCols, page.config.largeRows, cols, rows);
      }
    }
    return null;
  }
  const hit = locateCell(indexLayout([page]), char.lineId, char.cp);
  if (!hit) return null;
  const left = page.colStarts[hit.bandIdx] + colOffset + hit.item.c + (hit.item.halfShift ?? 0);
  return clampCellRect(left, hit.item.r + hit.index, 1, 1, cols, rows);
}

/** 原图上的一个小格，坐标同 blank_cells：band 从右数，col／row 在本大列内从左上数。 */
export interface ScanCell {
  band: number;
  col: number;
  row: number;
}

/** 原图上的落点（原图像素）→ 所在小格。各大列之外（版心、纸边）和图像外返回 null。 */
export function scanCellAt(scan: ScanGrid, x: number, y: number): ScanCell | null {
  if (!(x >= 0 && x < scan.width && y >= 0 && y < scan.height)) return null;
  for (const [band, [x1, y1, x2, y2]] of scan.bands.entries()) {
    if (!(x1 <= x && x < x2 && y1 <= y && y < y2)) continue;
    // 按大列的完整宽度换算：被图像边缘裁掉一截的大列，剩下的格子仍落在原位
    return {
      band,
      col: Math.min(1, Math.floor((x - x1) / (x2 - x1) * 2)),
      row: Math.min(23, Math.floor((y - y1) / (y2 - y1) * 24)),
    };
  }
  return null;
}

/** 原图小格 → 该格的字（activeCellRect 的逆映射，同一占格口径）：大字格给出大字元素，
 *  小字给出该格字符（含空位）；版框外、没有排到字的空格返回 null。 */
export function cellCharAt(page: L3Page, cell: ScanCell): CharHighlight | null {
  const { rows, colOffset } = getPageFrame(page);
  const { expectedBands, smallColumnsPerBand } = page.config;
  if (expectedBands === null || cell.band < 0 || cell.band >= expectedBands ||
      cell.col < 0 || cell.col >= smallColumnsPerBand || cell.row < 0 || cell.row >= rows) return null;
  const col = (expectedBands - 1 - cell.band) * smallColumnsPerBand + cell.col;
  let hit: CharHighlight | null = null;
  let large = false;
  page.bands.forEach((band, bi) => {
    for (const item of band.items) {
      const bounds = getItemBounds(item, page.config);
      const left = page.colStarts[bi] + colOffset + bounds.x;
      if (!(Math.floor(left) <= col && col < Math.ceil(left + bounds.width) &&
            bounds.y <= cell.row && cell.row < bounds.y + bounds.height)) continue;
      if (item.kind === "large") {
        hit = { kind: "large", elId: item.elId };
        large = true;
      } else if (!large) {
        hit = { kind: "cell", lineId: item.lineId, cp: item.rawRanges[cell.row - bounds.y][0] };
      }
    }
  });
  return hit;
}

function clampCellRect(left: number, top: number, width: number, height: number, cols: number, rows: number): PageCellRect | null {
  const rect = {
    colStart: Math.max(0, Math.floor(left)),
    colEnd: Math.min(cols, Math.ceil(left + width)),
    rowStart: Math.max(0, top),
    rowEnd: Math.min(rows, top + height),
  };
  return rect.colStart < rect.colEnd && rect.rowStart < rect.rowEnd ? rect : null;
}

/** 只验证支持的版式；原图定位和空格检测不接受草稿的占格先验。 */
export function assertScanGridLayout(page: L3Page): void {
  const { config } = page;
  if (config.expectedBands !== 8 || config.smallColumnsPerBand !== 2 ||
      config.rowCap !== 24 || config.largeCols !== 2 || config.largeRows !== 2) {
    throw new Error("原图字格暂仅支持康熙字典 8×12 版式");
  }
}
