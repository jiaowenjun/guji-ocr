// 渲染图内容框外的版框粗线：与原图边栏同一比例。竖线在哪一侧由页码定（书脑在另一侧）。
import type { PagePaperFrame } from "@/components/matrix/PagePaper";

/** 边栏粗线在原始扫描图上的量值，换成页宽的比例：2026-12-01 抽 28 页（宽 1904 的原图），
 *  线宽中位数 17px、粗线内侧到正文块中位数 20px（上、下各 17–18，竖线 22–24）。按页宽给，
 *  纸面显示多宽就按多宽算，不依赖原图尺寸先到手 */
const LINE = 17 / 1904;
const GAP = 20 / 1904;
/** 线宽下限（显示像素）：面板窄时也粗过内容框的 1px 边线 */
const MIN_LINE = 2;
/** 按比例算出来之后的显示像素修正（用户定）：线比原图再粗 1px、留白比原图再窄 1px */
const LINE_FIX = 1;
const GAP_FIX = -1;

/** 页码 → 粗框的三条边：上、下两条横线和书脑对侧的竖线，书脑（鱼尾栏）那一侧是页面边缘、留白。
 *  奇数页是右半叶、书脑在右（竖线在左），偶数页是左半叶、书脑在左（竖线在右）——与
 *  tools/dataset/scan_source.py 的开表映射（奇数页取 R 半、偶数页取 L 半）同一条规则。
 *  width 是纸面的显示宽（与原图同宽）；还没有宽度时不画 */
export function thickFrame(page: number, width: number): PagePaperFrame | undefined {
  if (!(width > 0)) return undefined;
  return {
    thickness: Math.max(MIN_LINE, LINE * width + LINE_FIX),
    gap: Math.max(0, GAP * width + GAP_FIX),
    side: page % 2 ? "left" : "right",
  };
}
