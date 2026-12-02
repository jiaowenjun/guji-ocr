// 校对页的当前页：清单里的位置、跨会话记住停在哪页、显式跳转与最近位置、循环翻页、键盘翻页，以及加页后跳到新页。
import { useCallback, useEffect, useMemo, useState } from "react";
import type { PageEntry } from "./page-entry";
import { readLastPage, readRecent, remember, writeLastPage, writeRecent } from "./page-nav-store";

const NO_RECENT: number[] = [];

/**
 * scope 是数据集 id：上次停的页、最近位置按它分别记在 localStorage 里。不给就不记，每次从第一页起。
 * 显式跳转（跳页面板、缩略图）离开的页进最近位置，顺序翻页不进。
 */
export function usePageNav(index: readonly PageEntry[] | null, scope?: string) {
  const [idx, setIdx] = useState(0);
  // 要跳去的页码（加页之后）：清单刷新、新页出现在里面时才跳
  const [target, setTarget] = useState<number | null>(null);
  // 上次停的页：清单第一次到手时读一次。undefined＝还没读，null＝读过（没有，或已经用过）
  const [resume, setResume] = useState<number | null | undefined>(undefined);
  const positions = useMemo(() => {
    const map = new Map<number, number>();
    index?.forEach((p, i) => map.set(p.page, i));
    return map;
  }, [index]);
  if (index && resume !== null) {
    const i = resume === undefined ? positions.get(readLastPage(scope ?? "") ?? -1) ?? -1 : resume;
    if (i >= 0) setIdx(i);
    setResume(null);
  }
  /** 显式跳转离开过的页，最近的在前；null＝清单还没到手 */
  const [recent, setRecent] = useState<number[] | null>(null);
  if (index && recent === null) setRecent(readRecent(scope ?? ""));
  if (index && target !== null) {
    const i = positions.get(target) ?? -1;
    if (i >= 0) {
      // 在远处加页也是一次跳转：离开的页记进最近位置（紧挨着新页的不记）
      const from = index[idx]?.page;
      if (recent && from !== undefined && Math.abs(i - idx) > 1) setRecent(remember(recent, from));
      setIdx(i);
      setTarget(null);
    }
  }

  const page = index?.[idx]?.page;
  useEffect(() => {
    if (page !== undefined && scope) writeLastPage(scope, page);
  }, [page, scope]);
  useEffect(() => {
    if (recent !== null && scope) writeRecent(scope, recent);
  }, [recent, scope]);

  const count = index?.length ?? 0;
  /** 前后翻 delta 页，在全集里循环 */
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

  /** 跳到清单里的某个位置（跳页面板、缩略图）：离开的页记进最近位置 */
  const goTo = useCallback((i: number) => {
    const from = index?.[idx]?.page;
    if (from !== undefined && i !== idx) setRecent((pages) => remember(pages ?? [], from));
    setIdx(i);
  }, [index, idx]);

  return { idx, entry: index?.[idx], goTo, step, jumpTo: setTarget, recent: recent ?? NO_RECENT };
}

/**
 * Ctrl+G 打开跳页面板。在 window 的捕获阶段拦：编辑器聚焦时也生效——CodeMirror 的键位处理挂在编辑区上，
 * 事件到不了那里。输入法组字中的按键不管。
 */
export function useJumpShortcut(onOpen: () => void) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() !== "g" || !e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || e.isComposing) return;
      e.preventDefault();
      e.stopPropagation();
      onOpen();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [onOpen]);
}
