// 渲染图 + 缺 * 提示、圈注预览、页尾候选字。格的坐标换算在 ring-previews.ts（缺 * 的 starCells、圈注的 ringShown）
// 和 tail-hint.ts；点击沿用原图侧、编辑器侧的回调，三处行为一致。只改编辑缓冲，写盘交给自动保存。
// pages 是「未录的圈注、缺的 * 都补上之后」排出来的页面（见 DatasetWorkspace），圈注和 * 的预览因此各占一格。
import { useMemo, type ComponentProps } from "react";
import { MatrixPages, type CellHint } from "@/components/matrix/MatrixPages";
import type { RingHint } from "./circled-labels";
import { cellKey, type MissingStarHint } from "./missing-stars";
import { ringKey } from "./ring-previews";
import { tailCellHint, tailKey, type TailHint } from "./tail-hint";

type Props = Omit<ComponentProps<typeof MatrixPages>, "cellHints" | "onCellHint" | "onCellHintDismiss"> & {
  /** 当前页的缺 * 提示（已滤掉右键删除的） */
  starHints: readonly MissingStarHint[];
  /** 缺 * 的预览在渲染图上的格：按 pages 的版式算出（ring-previews.ts 的 starCells），每个 * 自己的一格 */
  starCells: readonly CellHint[];
  /** 左键：补上 */
  onStarHint: (hint: MissingStarHint) => void;
  /** 右键：删除这个提示 */
  onStarDismiss: (hint: MissingStarHint) => void;
  /** 当前页的圈注（已滤掉右键删除的）：转写里还没有的画成预览，已录的不画 */
  ringHints?: readonly RingHint[];
  /** 圈注预览在渲染图上的格：按 pages 的版式算出（ring-previews.ts 的 ringShown） */
  ringCells?: readonly CellHint[];
  /** 左键：补上圈注 */
  onRingHint?: (hint: RingHint) => void;
  /** 右键：删除这个提示 */
  onRingDismiss?: (hint: RingHint) => void;
  /** 页尾待核的候选字（已滤掉右键删除的）：逐个预先画在页尾的红格上 */
  tailHints?: readonly TailHint[];
  /** 左键：补到页尾（第 k 格补上前 k 字） */
  onTailHint?: (hint: TailHint) => void;
  /** 右键：删除这个提示 */
  onTailDismiss?: (hint: TailHint) => void;
};

const NO_TAIL: readonly TailHint[] = [];

export function StarHintedMatrix({ pages, starHints, starCells, onStarHint, onStarDismiss, ringHints = [], ringCells = [], onRingHint, onRingDismiss, tailHints = NO_TAIL, onTailHint, onTailDismiss, ...rest }: Props) {
  const page = pages[0];
  const cellHints = useMemo(() => {
    if (!page) return [];
    const tailCells = tailHints.flatMap((hint) => { const cell = tailCellHint(page, hint); return cell ? [cell] : []; });
    return [...starCells, ...ringCells, ...tailCells];
  }, [page, starCells, ringCells, tailHints]);
  // 三种提示的 key 不会撞：缺 * 的是「大列:列:行」，圈注带 ring: 前缀，页尾候选字带 tail: 前缀
  const byKey = useMemo(() => new Map<string, MissingStarHint | RingHint | TailHint>([
    ...starHints.map((hint) => [cellKey(hint.scan), hint] as const),
    ...ringHints.map((hint) => [ringKey(hint.ring), hint] as const),
    ...tailHints.map((hint) => [tailKey(hint.cell), hint] as const),
  ]), [starHints, ringHints, tailHints]);
  // 左键补上、右键删除：按 key 找回提示，交给各自的回调
  const act = (key: string, onStar: (hint: MissingStarHint) => void, onRing?: (hint: RingHint) => void, onTail?: (hint: TailHint) => void) => {
    const hint = byKey.get(key);
    if (!hint) return;
    if ("scan" in hint) onStar(hint);
    else if ("ring" in hint) onRing?.(hint);
    else onTail?.(hint);
  };
  return (
    <MatrixPages
      {...rest}
      pages={pages}
      cellHints={page && cellHints.length ? new Map([[page, cellHints]]) : undefined}
      onCellHint={(key) => act(key, onStarHint, onRingHint, onTailHint)}
      onCellHintDismiss={(key) => act(key, onStarDismiss, onRingDismiss, onTailDismiss)}
    />
  );
}
