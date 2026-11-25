// 原图台：扫描图及其上的识别叠加层。双击原图字格与双击渲染图字格同一落点——
// 落点换算成页面小格，取该格的字交给编辑器定位（链路与渲染侧共用，见 DatasetWorkspace）。
// 不随「字格／原图字格／仅显示空格」开关变化：定位靠的是识别结果，不是画出来的格线。
import { useRef, type ReactNode } from "react";
import type { L3Page } from "@/ir/layout3";
import type { CharHighlight } from "@/ir/types";
import { cellCharAt, scanCellAt, type ScanGrid } from "./scan-grid";

const onButton = (target: EventTarget | null) => target instanceof Element && target.closest("button") !== null;

export function ScanImage({
  width, image, alt, grid, page, onCharDoubleClick, children,
}: {
  width: number;
  image: string;
  alt: string;
  grid?: ScanGrid;
  /** 当前渲染页；缺省（尚未解析出页面）时不定位 */
  page?: L3Page;
  onCharDoubleClick: (char: CharHighlight) => void;
  children?: ReactNode;
}) {
  // 双击的第一下落在哪个元素上。缺 *／圈注提示是按钮，点一下就补上并随即消失或失去响应，
  // 第二下落到图上，dblclick 自己的 target 已经看不出这次双击原本点的是按钮。
  const pressed = useRef<EventTarget | null>(null);
  return (
    <div
      className="relative mx-auto"
      style={{ width }}
      onClickCapture={(event) => {
        if (event.detail <= 1) pressed.current = event.target;
      }}
      onDoubleClick={(event) => {
        // 原本点的是提示／圈注按钮：那是按钮自己的事（补 *、补圈注），不定位
        if (onButton(pressed.current) || onButton(event.target)) return;
        if (!grid || !page) return;
        const rect = event.currentTarget.getBoundingClientRect();
        if (!(rect.width > 0 && rect.height > 0)) return;
        const cell = scanCellAt(
          grid,
          (event.clientX - rect.left) / rect.width * grid.width,
          (event.clientY - rect.top) / rect.height * grid.height,
        );
        const char = cell ? cellCharAt(page, cell) : null;
        if (!char) return;
        event.preventDefault();
        onCharDoubleClick(char);
      }}
    >
      <img src={`/dataset/images/${image}`} alt={alt} className="block w-full select-none" draggable={false} />
      {children}
    </div>
  );
}
