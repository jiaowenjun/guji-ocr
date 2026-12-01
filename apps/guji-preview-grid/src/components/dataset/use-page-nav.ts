// 校对页的当前页：清单里的位置、循环翻页、键盘翻页，以及加页后跳到新页。
import { useCallback, useEffect, useState } from "react";
import type { PageEntry } from "./page-entry";

export function usePageNav(index: readonly PageEntry[] | null) {
  const [idx, setIdx] = useState(0);
  // 要跳去的页码（加页之后）：清单刷新、新页出现在里面时才跳
  const [target, setTarget] = useState<number | null>(null);
  if (index && target !== null) {
    const i = index.findIndex((p) => p.page === target);
    if (i >= 0) {
      setIdx(i);
      setTarget(null);
    }
  }

  const count = index?.length ?? 0;
  /** 前后翻 delta 页，在全集里循环（不受清单筛选影响） */
  const step = useCallback((delta: number) => {
    if (count > 0) setIdx((i) => (i + delta + count) % count);
  }, [count]);

  // ←/→、Ctrl-N/P 翻页（编辑器/表单聚焦时不劫持——Ctrl-N/P 是 CodeMirror 行移动）
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (count === 0 || (e.target as HTMLElement | null)?.closest(".cm-editor, input, textarea, select")) return;
      const np = (e.ctrlKey || e.metaKey) && !e.altKey ? e.key.toLowerCase() : null;
      if (np === "n" || np === "p") e.preventDefault(); // Ctrl-P 别落进浏览器打印
      if (e.key === "ArrowRight" || np === "n") step(1);
      else if (e.key === "ArrowLeft" || np === "p") step(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [count, step]);

  return { idx, entry: index?.[idx], goTo: setIdx, step, jumpTo: setTarget };
}
