import type { CSSProperties, ReactNode } from "react";
import type { LayoutDiagnostic } from "@/ir/layout-diagnostics";
import "./page-paper.css";

/** 版框粗线：原图边栏的外框（四周双线里粗的那一道），三条边——上、下两条横线通到页面边缘，
 *  竖线在书脑对侧；书脑（鱼尾栏）那一侧就是页面边缘，不画、留白占位。尺寸都是显示像素 */
export interface PagePaperFrame {
  /** 线宽 */
  thickness: number;
  /** 粗线内侧到内容框的留白（原图里这一道是内细线） */
  gap: number;
  /** 竖线在哪一侧（书脑在另一侧） */
  side: "left" | "right";
}

export interface PagePaperLayout {
  width: number;
  minHeight: number;
  padding: { top: number; left: number; right: number };
  background?: string;
  unit: number;
  unitV: number;
  /** 内容框外的版框粗线；缺省不画（没有原图可比对的场合） */
  frame?: PagePaperFrame;
}

/** 纸张负责页码、背景、边距和缩放变量；内部矩阵只负责版框与字格。 */
export function PagePaper({ pageNo, diagnostics, layout, children }: {
  pageNo: number;
  diagnostics: LayoutDiagnostic[];
  layout?: PagePaperLayout;
  children: ReactNode;
}) {
  const warnings = diagnostics.filter((d) => d.severity !== "info");
  const frame = layout?.frame;
  return (
    <div
      data-paper
      className="page-paper"
      style={layout ? {
        width: layout.width,
        minHeight: layout.minHeight,
        paddingTop: layout.padding.top,
        paddingLeft: layout.padding.left,
        paddingRight: layout.padding.right,
        background: layout.background,
        "--guji-unit": `${layout.unit}px`,
        "--guji-unit-v": `${layout.unitV}px`,
      } as CSSProperties : undefined}
    >
      <div className="page-title" title={warnings.map((d) => d.message).join("；") || undefined}>
        {pageNo}{warnings.length > 0 && <span className="m-layout-warning" aria-label="版式需核对"> ⚠</span>}
      </div>
      {/* 粗框按内容框的边缘定位，所以内容框外再套一层：纸张有最小高度、会被撑高，底边不能按纸张底边算 */}
      <div className="page-body">
        {children}
        {frame && layout ? (
          <div
            className="page-frame"
            data-frame-side={frame.side}
            aria-hidden="true"
            style={{
              "--guji-frame-line": `${frame.thickness}px`,
              "--guji-frame-gap": `${frame.gap}px`,
              // 两条横线一直画到页面边缘：书脑那一侧的纸边有多宽就伸多宽
              "--guji-frame-edge": `${frame.side === "right" ? layout.padding.left : layout.padding.right}px`,
            } as CSSProperties}
          />
        ) : null}
      </div>
    </div>
  );
}
