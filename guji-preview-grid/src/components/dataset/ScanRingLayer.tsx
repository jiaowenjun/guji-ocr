// 原图侧圈注层：把识别出的圈画回原图。未录的是琥珀色圆环加标签——左键在字头前补 #(标签)，右键删除提示；
// 标签不是从图上读出、而是按字头余画推定的，环内多一圈点线。已录的只留一圈淡色描边。只有未录的圈可点，其余不拦截鼠标。
import { ringTitle, type RingHint } from "./circled-labels";
import type { ScanGrid } from "./scan-grid";

export function ScanRingLayer({ grid, hints, onHint, onDismiss }: {
  grid: ScanGrid;
  hints: readonly RingHint[];
  /** 左键：补上圈注 */
  onHint: (hint: RingHint) => void;
  /** 右键：删除这个提示 */
  onDismiss: (hint: RingHint) => void;
}) {
  if (!hints.length) return null;
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden" data-scan-rings>
      {grid.bands.map(([x1, y1, x2, y2], band) => {
        const own = hints.filter((hint) => hint.ring.band === band);
        if (!own.length) return null;
        return (
          <div key={band} className="absolute" style={{
            left: `${x1 / grid.width * 100}%`, top: `${y1 / grid.height * 100}%`,
            width: `${(x2 - x1) / grid.width * 100}%`, height: `${(y2 - y1) / grid.height * 100}%`,
          }}>
            {own.map((hint) => {
              const { x, y, r } = hint.ring;
              // 大列内的局部比例；大列框与整图同比例缩放，圆不会变成椭圆
              const place = {
                left: `${(x - r - x1) / (x2 - x1) * 100}%`, top: `${(y - r - y1) / (y2 - y1) * 100}%`,
                width: `${2 * r / (x2 - x1) * 100}%`, height: `${2 * r / (y2 - y1) * 100}%`,
              };
              const state = hint.done ? "done" : hint.certain ? "pending" : "uncertain";
              const label = hint.withheld ? "?" : hint.ring.label ?? "?";
              if (hint.done) return (
                <span key={`${band}:${x}:${y}`} data-scan-ring={state} className="scan-ring scan-ring-done" style={place} title={ringTitle(hint)} />
              );
              return (
                <button
                  key={`${band}:${x}:${y}`}
                  type="button"
                  data-scan-ring={state}
                  data-long={(hint.ring.label?.length ?? 0) >= 3 ? "" : undefined}
                  data-inferred={hint.ring.by ? "" : undefined}
                  className={`scan-ring scan-ring-pending${hint.certain ? "" : " scan-ring-uncertain"}${hint.ring.by ? " scan-ring-inferred" : ""}`}
                  style={place}
                  title={ringTitle(hint)}
                  aria-label={ringTitle(hint)}
                  onClick={() => onHint(hint)}
                  // 右键（mac 上还有 Ctrl-点按）：删除提示，不弹系统菜单
                  onContextMenu={(event) => { event.preventDefault(); onDismiss(hint); }}
                >{label}</button>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}
