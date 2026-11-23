// 原图侧缺 * 提示：盖在对应空格上的可点击小格。只在原图空格显示时渲染，且不改动 ScanGridLines 的空格元素。
import { hintTitle, type MissingStarHint } from "./missing-stars";
import type { ScanGrid } from "./scan-grid";

export function ScanHintLayer({ grid, hints, onHint }: {
  grid: ScanGrid;
  hints: readonly MissingStarHint[];
  onHint: (hint: MissingStarHint) => void;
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
              />
            ))}
          </div>
        );
      })}
    </div>
  );
}
