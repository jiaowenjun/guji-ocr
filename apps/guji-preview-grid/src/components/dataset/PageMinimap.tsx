// 页缩略图：整份清单画成一条状态色带（草稿灰、初校琥珀、精校绿），卷界一道道细线，当前页一道游标，
// 一眼看出走到哪、草稿散在哪、走到哪一卷。工具栏里是 120px 的窄条；跳页面板里更宽，下面还标卷名。
// 按下拖动只预览指针下那一页，松手才跳一次——拖过的页一张都不加载；拖出色带再松手是取消。
// 键盘：焦点在色带上时 ←/→ 照常翻页（全局按键，见 use-page-nav）。
import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { cn } from "cn";
import { STATUS_META, statusOf, type PageEntry } from "./page-entry";
import {
  drawMinimap, MINIMAP_HEIGHT, MINIMAP_WIDTH, pageAtX, statusRuns, xOfPage, type MinimapTick,
} from "./page-minimap";

const NO_TICKS: readonly MinimapTick[] = [];
const NO_LABELS: readonly { x: number; text: string }[] = [];

export function PageMinimap({ index, idx, onGo, width = MINIMAP_WIDTH, ticks = NO_TICKS, labels = NO_LABELS, describe }: {
  index: readonly PageEntry[];
  idx: number;
  onGo: (i: number) => void;
  /** 色带宽度（CSS 像素） */
  width?: number;
  /** 卷界刻度 */
  ticks?: readonly MinimapTick[];
  /** 色带下面标的卷名（横坐标已是像素） */
  labels?: readonly { x: number; text: string }[];
  /** 指针下那一页的说明；不给就是「@页 · 状态」 */
  describe?: (entry: PageEntry) => string;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const count = index.length;
  const runs = useMemo(() => statusRuns(index), [index]);
  /** 指针下的清单位置；按住拖动时是松手要去的页 */
  const [hover, setHover] = useState<number | null>(null);
  const [pressed, setPressed] = useState(false);

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return; // 没有画布环境（jsdom）就不画
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(MINIMAP_HEIGHT * dpr);
    drawMinimap(ctx, width, MINIMAP_HEIGHT, dpr, runs, count, idx, ticks);
  }, [runs, count, idx, ticks, width]);

  /** 指针落在第几页；inside：指针还在色带上或紧挨着（左右各让 4px），拖远了松手算取消 */
  const locate = (e: ReactPointerEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - rect.left;
    return { i: pageAtX(x, rect.width, count), inside: x >= -4 && x <= rect.width + 4 };
  };
  const capture = (el: HTMLCanvasElement, id: number) => {
    try {
      el.setPointerCapture(id);
    } catch {
      /* 没有这个指针（合成事件）：松手就只认落在色带上的 */
    }
  };
  const cancel = () => {
    setPressed(false);
    setHover(null);
  };

  const current = index[idx];
  const shown = hover !== null ? index[hover] : null;
  const label = (entry: PageEntry) => (describe ? describe(entry) : `@${entry.page} · ${STATUS_META[statusOf(entry)].label}`);
  return (
    <div className="relative">
      <div className="flex h-7 items-center">
      <canvas
        ref={ref}
        role="slider"
        tabIndex={0}
        aria-label="页缩略图"
        aria-valuemin={index[0]?.page ?? 0}
        aria-valuemax={index[count - 1]?.page ?? 0}
        aria-valuenow={current?.page ?? 0}
        aria-valuetext={current ? label(current) : undefined}
        className="block cursor-pointer touch-none"
        style={{ width, height: MINIMAP_HEIGHT }}
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          setPressed(true);
          capture(e.currentTarget, e.pointerId);
          setHover(locate(e).i);
        }}
        onPointerMove={(e) => setHover(locate(e).i)}
        onPointerUp={(e) => {
          if (!pressed) return;
          const { i, inside } = locate(e);
          setPressed(false);
          setHover(inside ? i : null);
          if (inside && i !== idx) onGo(i);
        }}
        onLostPointerCapture={() => setPressed(false)}
        onPointerCancel={cancel}
        onPointerLeave={() => {
          if (!pressed) setHover(null);
        }}
      />
      {shown ? (
        <div
          className={cn(
            "pointer-events-none absolute top-full z-50 mt-1 -translate-x-1/2 whitespace-nowrap rounded-md px-2 py-1 text-xs shadow",
            pressed ? "bg-primary text-primary-foreground" : "bg-foreground text-background",
          )}
          style={{ left: Math.min(Math.max(xOfPage(hover ?? 0, width, count), 56), width - 56) }}
        >
          {pressed ? `松手跳到 ${label(shown)}` : label(shown)}
        </div>
      ) : null}
      </div>
      {labels.length > 0 ? (
        <div className="relative h-4">
          {labels.map(({ x, text }) => (
            <span
              key={x}
              className="text-muted-foreground pointer-events-none absolute block text-[11px] leading-4 whitespace-nowrap"
              style={{ left: x }}
            >
              {text}
            </span>
          ))}
        </div>
      ) : null}
    </div>
  );
}
