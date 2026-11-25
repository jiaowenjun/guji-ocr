// 渲染图 + 缺 * 提示。坐标换算在 star-cell-hints.ts；点击沿用原图侧、编辑器侧的两个回调，三处行为一致。
// 只改编辑缓冲，写盘交给自动保存。
import { useCallback, useMemo, type ComponentProps } from "react";
import { MatrixPages } from "@/components/matrix/MatrixPages";
import { cellKey, type MissingStarHint } from "./missing-stars";
import { starCellHints } from "./star-cell-hints";

type Props = Omit<ComponentProps<typeof MatrixPages>, "cellHints" | "onCellHint" | "onCellHintDismiss"> & {
  /** 当前页的缺 * 提示（已滤掉右键删除的） */
  starHints: readonly MissingStarHint[];
  /** 左键：补上 */
  onStarHint: (hint: MissingStarHint) => void;
  /** 右键：删除这个提示 */
  onStarDismiss: (hint: MissingStarHint) => void;
};

export function StarHintedMatrix({ pages, starHints, onStarHint, onStarDismiss, ...rest }: Props) {
  const page = pages[0];
  const cellHints = useMemo(() => (page ? starCellHints(page, starHints) : []), [page, starHints]);
  const byKey = useMemo(() => new Map(starHints.map((hint) => [cellKey(hint.scan), hint])), [starHints]);
  const hintAt = useCallback((key: string) => byKey.get(key), [byKey]);
  return (
    <MatrixPages
      {...rest}
      pages={pages}
      cellHints={page && cellHints.length ? new Map([[page, cellHints]]) : undefined}
      onCellHint={(key) => { const hint = hintAt(key); if (hint) onStarHint(hint); }}
      onCellHintDismiss={(key) => { const hint = hintAt(key); if (hint) onStarDismiss(hint); }}
    />
  );
}
