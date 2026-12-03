// 渲染列的纸面几何：原图显示宽、等比纸边、字格尺寸、版框粗线与书脑。纯函数。
// 渲染列包一层与扫描同尺寸的「纸」，内容区对齐版框；渲染 unit 对齐版框内容宽（而非整图宽）。
import type { PagePaperFrame, PagePaperLayout } from "@/components/matrix/PagePaper";
import { resolvePageScan, type DatasetConfig } from "@/datasets/config";
import type { PageEntry } from "./page-entry";
import { leafNumber, type RegisterInfo } from "./register-info";
import type { ScanGrid } from "./scan-grid";
import { thickFrame } from "./thick-frame";

interface Size { width: number; height: number }
interface Box { left: number; right: number; top: number; bottom: number }

const NO_MARGIN: Box = { left: 0, right: 0, top: 0, bottom: 0 };

/** 版框外的纸边（原图像素）：识别出网格时按各大列的外沿量（左右取两端大列、上下取各列平均），
 *  否则（没有网格，或网格一条大列也没有——无小字页的归类结果）按配置里的边距从清单尺寸换算到原图尺寸 */
function scanMargin(grid: ScanGrid | undefined, legacy: Box, scanSize: Size | undefined, entry: PageEntry | undefined): Box {
  if (grid?.bands.length) {
    const { bands } = grid;
    return {
      left: Math.max(0, bands[bands.length - 1][0]),
      right: Math.max(0, grid.width - bands[0][2]),
      top: bands.reduce((sum, band) => sum + band[1], 0) / bands.length,
      bottom: grid.height - bands.reduce((sum, band) => sum + band[3], 0) / bands.length,
    };
  }
  const w = scanSize?.width ?? 0, h = scanSize?.height ?? 0;
  const ew = entry?.width || 1, eh = entry?.height || 1;
  return {
    left: (legacy.left * w) / ew,
    right: (legacy.right * w) / ew,
    top: (legacy.top * h) / eh,
    bottom: (legacy.bottom * h) / eh,
  };
}

/** 书脑下半格四项（卷名、部首、余画、页码）放进书脑；没查到（奇数页不查）就只画线框 */
function withRegisterInfo(frame: PagePaperFrame | undefined, info: RegisterInfo | null): PagePaperFrame | undefined {
  if (!frame?.register || !info) return frame;
  return {
    ...frame,
    register: {
      ...frame.register,
      lower: {
        juan: info.juan ?? "",
        radical: info.radical,
        strokes: info.strokes,
        strokesPending: info.strokesPending,
        leaf: info.leaf === null ? null : leafNumber(info.leaf),
      },
    },
  };
}

export interface PaperGeometryInput {
  config: DatasetConfig | null;
  page: number | undefined;
  entry: PageEntry | undefined;
  /** 原图的自然像素（图片载入后量的，或网格识别给的，或清单里的） */
  scanSize: Size | undefined;
  grid: ScanGrid | undefined;
  /** 原图栏内容区的宽高 */
  viewport: Size;
  /** 渲染页的横向小列数、纵向小行数 */
  cols: number;
  rows: number;
  register: RegisterInfo | null;
}

export interface PaperGeometry {
  /** 原图显示宽（渲染纸面同比例） */
  displayWidth: number;
  /** 小格列宽 */
  unit: number;
  paper: Omit<PagePaperLayout, "minHeight">;
}

export function paperGeometry({ config, page, entry, scanSize, grid, viewport, cols, rows, register }: PaperGeometryInput): PaperGeometry {
  // 始终按原图高度适配视口；向下取整，避免 1px 溢出触发滚动条
  const displayWidth = scanSize && viewport.height > 0
    ? Math.floor((viewport.height * scanSize.width) / scanSize.height)
    : Math.max(200, viewport.width);
  const scan = config ? resolvePageScan(config, page ?? 0) : null;
  const margin = scanMargin(grid, scan?.margin ?? NO_MARGIN, scanSize, entry);
  const scale = scanSize ? displayWidth / scanSize.width : 0;
  const pad: Box = {
    left: margin.left * scale,
    right: margin.right * scale,
    top: margin.top * scale,
    bottom: margin.bottom * scale,
  };
  const unit = cols > 0 ? (displayWidth - pad.left - pad.right - 2) / cols : 25;
  // 纸面纵向：上 padding = 版框上边距等比值（内容顶边对齐版框上沿）。
  // unit 由宽度反推（正方形格），行数 × unit 比版框内容高矮约 6%：行高单独放大到 版框内容高 ÷ 行数
  // （--guji-unit-v），文字填满版框、底部无空白；列宽不变，左右版框对齐不受影响。
  // 固定整页行轨：短列不会被拉高；超高列仍裁剪并挂 m-over-mark 红条警示
  const contentHeight = scanSize ? (scanSize.height - margin.top - margin.bottom) * scale : 0;
  const unitV = rows > 0 ? contentHeight / rows : unit;
  // 内容框外的版框粗线、书脑里的线框和鱼尾：与原图同一比例，竖线在书脑对侧，书脑栏宽固定为一个小列列宽。
  // 保留站点图的 plain 开（书衣、衬纸）是整开、没有半叶边栏，不画
  const lines = grid?.source?.fallback_reason === "plain-spread" ? undefined : thickFrame(page ?? 0, displayWidth, unit);
  // 量出来的纸边时宽时窄：书脑那一侧的纸边改成列宽、纸宽随之微调，栏正好贴到页面边缘（内容框和另一侧纸边不动）
  const registerSide = lines?.register ? (lines.side === "right" ? "left" : "right") : null;
  const padding = registerSide ? { ...pad, [registerSide]: unit } : pad;
  return {
    displayWidth,
    unit,
    paper: {
      width: displayWidth - pad.left - pad.right + padding.left + padding.right,
      padding,
      background: scan?.background,
      unit,
      unitV,
      frame: withRegisterInfo(lines, register),
    },
  };
}
