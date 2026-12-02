// 页缩略图：整份清单画成一条状态色带（草稿灰、初校琥珀、精校绿），当前页一道游标，一眼看出走到哪、草稿散在哪。
// 按下拖动只预览指针下那一页，松手才跳一次——拖过的页一张都不加载；拖出色带再松手是取消。
// 键盘：焦点在色带上时 ←/→ 照常翻页（全局按键，见 use-page-nav）。
import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { cn } from "cn";
import { STATUS_META, statusOf, type PageEntry } from "./page-entry";
import { drawMinimap, MINIMAP_HEIGHT, MINIMAP_WIDTH, pageAtX, statusRuns, xOfPage } from "./page-minimap";

export function PageMinimap({ index, idx, onGo }: {
  index: readonly PageEntry[];
  idx: number;
  onGo: (i: number) => void;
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
    canvas.width = Math.round(MINIMAP_WIDTH * dpr);
    canvas.height = Math.round(MINIMAP_HEIGHT * dpr);
    drawMinimap(ctx, MINIMAP_WIDTH, MINIMAP_HEIGHT, dpr, runs, count, idx);
  }, [runs, count, idx]);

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
  const shown = hover !== null ? index[hover] : undefined;
  return (
    <div className="relative flex h-7 items-center">
      <canvas
        ref={ref}
        role="slider"
        tabIndex={0}
        aria-label="页缩略图"
        aria-valuemin={index[0]?.page ?? 0}
        aria-valuemax={index[count - 1]?.page ?? 0}
        aria-valuenow={current?.page ?? 0}
        aria-valuetext={current ? `@${current.page} · ${STATUS_META[statusOf(current)].label}` : undefined}
        className="block cursor-pointer touch-none"
        style={{ width: MINIMAP_WIDTH, height: MINIMAP_HEIGHT }}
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
          style={{ left: Math.min(Math.max(xOfPage(hover ?? 0, MINIMAP_WIDTH, count), 44), MINIMAP_WIDTH - 44) }}
        >
          {pressed ? `松手跳到 @${shown.page}` : `@${shown.page} · ${STATUS_META[statusOf(shown)].label}`}
        </div>
      ) : null}
    </div>
  );
}
