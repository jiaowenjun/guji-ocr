// 渲染图内容框外的版框粗线、书脑里的线框和鱼尾：与原图同一比例。竖线在哪一侧由页码定（书脑在另一侧）。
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

/** 书脑（鱼尾栏）在同批原图上的量值（2026-12-01，@540/541/350/361/798 奇偶各半，原图像素）：
 *  细竖线离正文块 10（6–13）；鱼尾上横线在栏高 21% 处（0.208–0.214）；上横线到黑鱼尾顶 11；
 *  黑鱼尾贴细竖线一侧高 65（62–66）、贴页面边缘一侧高 35（33–37）；斜线在斜底边下 12（10–15） */
const REGISTER_GAP = 10 / 1904;
const FISHTAIL_AT = 0.21;
const FISHTAIL_LEAD = 11 / 1904;
const FISHTAIL_TALL = 65 / 1904;
const FISHTAIL_SHORT = 35 / 1904;
const FISHTAIL_TAIL = 12 / 1904;
/** 栏比这还窄（纸边不够）就不画线框和鱼尾，只留白 */
const REGISTER_MIN = 20 / 1904;

/** 页码 → 粗框的三条边（上、下两条横线和书脑对侧的竖线）和书脑里的线框、鱼尾。
 *  奇数页是右半叶、书脑在右（竖线在左），偶数页是左半叶、书脑在左（竖线在右）——与
 *  tools/dataset/scan_source.py 的开表映射（奇数页取 R 半、偶数页取 L 半）同一条规则。
 *  width 是纸面的显示宽（与原图同宽），padding 是纸边（书脑那一侧的纸边有多宽，栏就有多宽；不给就不画书脑）；
 *  还没有宽度时不画 */
export function thickFrame(page: number, width: number, padding: { left: number; right: number } = { left: 0, right: 0 }): PagePaperFrame | undefined {
  if (!(width > 0)) return undefined;
  const side = page % 2 ? "left" : "right";
  const gap = REGISTER_GAP * width;
  const registerWidth = (side === "right" ? padding.left : padding.right) - gap;
  return {
    thickness: Math.max(MIN_LINE, LINE * width + LINE_FIX),
    gap: Math.max(0, GAP * width + GAP_FIX),
    side,
    register: registerWidth >= REGISTER_MIN * width ? {
      width: registerWidth,
      gap,
      at: FISHTAIL_AT,
      lead: FISHTAIL_LEAD * width,
      tall: FISHTAIL_TALL * width,
      short: FISHTAIL_SHORT * width,
      tail: FISHTAIL_TAIL * width,
    } : undefined,
  };
}
