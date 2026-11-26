// 原图侧缺 * 提示：盖在对应空格上的可点击小格。空格高亮常开：识别出网格即渲染，不随字格开关变化，
// 也不改动 ScanGridLines 的空格元素。
import { hintTitle, type MissingStarHint } from "./missing-stars";
import type { ScanGrid } from "./scan-grid";

export function ScanHintLayer({ grid, hints, onHint, onDismiss }: {
  grid: ScanGrid;
  hints: readonly MissingStarHint[];
  /** 左键：补上 */
  onHint: (hint: MissingStarHint) => void;
  /** 右键：删除这个提示 */
  onDismiss: (hint: MissingStarHint) => void;
}) {
  if (!hints.length) return null;
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden" data-scan-hints>
      {grid.bands.map(([x1, y1, x2, y2], band) => {
        const cells = hints.filter((hint) => hint.scan.band === band);
        if (!cells.length) return null;
        return (
          <div key={band} className="absolute" style={{
            left: `${x1 / grid.width * 100}%`, top: `${y1 / grid.height * 100}%`,
            width: `${(x2 - x1) / grid.width * 100}%`, height: `${(y2 - y1) / grid.height * 100}%`,
          }}>
            {cells.map((hint) => (
              <button
                key={`${hint.scan.band}:${hint.scan.col}:${hint.scan.row}`}
                type="button"
                data-scan-hint={hint.certain ? "certain" : "uncertain"}
                className={`scan-hint-cell${hint.certain ? "" : " scan-hint-cell-uncertain"}`}
                title={hintTitle(hint)}
                aria-label={hintTitle(hint)}
                style={{ left: `${hint.scan.col / 2 * 100}%`, top: `${hint.scan.row / 24 * 100}%`, width: "50%", height: `${100 / 24}%` }}
                onClick={() => onHint(hint)}
                // 右键（mac 上还有 Ctrl-点按）：删除提示，不弹系统菜单
                onContextMenu={(event) => { event.preventDefault(); onDismiss(hint); }}
              />
            ))}
          </div>
        );
      })}
    </div>
  );
}
