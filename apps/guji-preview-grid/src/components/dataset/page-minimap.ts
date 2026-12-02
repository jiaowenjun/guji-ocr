// 页缩略图的纯函数：横坐标与清单位置互算、并段、画法。画布组件见 PageMinimap.tsx。
import { statusOf, type PageEntry, type PageStatus } from "./page-entry";

export const MINIMAP_WIDTH = 120;
export const MINIMAP_HEIGHT = 12;

const COLORS: Record<PageStatus, string> = { draft: "#b4b0aa", first: "#e2a63d", final: "#45ad7f" };

/** 连续同状态的页并成一段：[起, 止, 标签]，止不含 */
type Run = [from: number, to: number, status: PageStatus];

/** 卷界刻度：清单位置；major＝这里换了集 */
export interface MinimapTick {
  i: number;
  major: boolean;
}

/** 横坐标 → 清单位置：x 落在第几格，越界夹到两端；清单为空或宽度为 0 算第 0 页 */
export function pageAtX(x: number, width: number, count: number): number {
  if (count <= 0 || width <= 0) return 0;
  return Math.floor(Math.min(Math.max(x / width, 0), 0.999999) * count);
}

/** 清单位置 → 横坐标（那一格的中点） */
export function xOfPage(i: number, width: number, count: number): number {
  return count > 0 ? ((i + 0.5) / count) * width : 0;
}

/** 并段：段数远少于页数，画起来快 */
export function statusRuns(index: readonly PageEntry[]): Run[] {
  const runs: Run[] = [];
  index.forEach((entry, i) => {
    const status = statusOf(entry);
    const last = runs[runs.length - 1];
    if (last && last[2] === status) last[1] = i + 1;
    else runs.push([i, i + 1, status]);
  });
  return runs;
}

/**
 * 画色带、卷界刻度和游标。初校、精校铺底色，草稿一段段叠上去——1662 页挤在 120px 里一页不到一个设备像素，
 * 所以草稿至少画 1 个设备像素宽，单页才看得见（挨着的并成一道）。每卷头一页一道细线（换集的那道深些），
 * 压在游标下面。游标压在当前页那一格的中点。
 */
export function drawMinimap(
  ctx: CanvasRenderingContext2D, width: number, height: number, dpr: number, runs: readonly Run[], count: number, idx: number,
  ticks: readonly MinimapTick[] = [],
) {
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  if (count <= 0) return;
  const at = (i: number) => (i / count) * width;
  ctx.save();
  ctx.beginPath();
  if (typeof ctx.roundRect === "function") ctx.roundRect(0, 0, width, height, height / 2);
  else ctx.rect(0, 0, width, height);
  ctx.clip();
  for (const [from, to, status] of runs) {
    if (status === "draft") continue;
    ctx.fillStyle = COLORS[status];
    ctx.fillRect(at(from), 0, at(to) - at(from), height);
  }
  ctx.fillStyle = COLORS.draft;
  for (const [from, to, status] of runs) {
    if (status !== "draft") continue;
    ctx.fillRect(at(from), 0, Math.max(at(to) - at(from), 1 / dpr), height);
  }
  for (const { i, major } of ticks) {
    if (i <= 0) continue; // 第 0 页的刻度就是色带左端
    const x = Math.round(xOfPage(i, width, count) * dpr) / dpr; // 贴着设备像素，线才是实的
    ctx.fillStyle = major ? "rgba(28, 25, 23, 0.62)" : "rgba(28, 25, 23, 0.3)";
    ctx.fillRect(x, 0, 1 / dpr, height);
  }
  const cx = xOfPage(idx, width, count);
  ctx.fillStyle = "rgba(255, 255, 255, 0.85)"; // 白边：两种底色、深浅主题上都看得见
  ctx.fillRect(cx - 1.5, 0, 3, height);
  ctx.fillStyle = "#1c1917";
  ctx.fillRect(cx - 0.5, 0, 1, height);
  ctx.restore();
}
