// 校对页的自动保存接线：编辑缓冲、写盘、通知与离开页面前的收尾。Autosave 本身与 React 无关（autosave.ts），
// 这里把它挂到当前页上：缓冲一变就防抖写盘，逐处改动随请求记入草稿变动历史。
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { toast } from "sonner";
import type { DocChange } from "@/components/editor/changes";
import { Autosave, type SaveRequest } from "./autosave";

/** 写盘；没写上就抛错，信息给用户看。keepalive：离开页面前发出的那一次不被取消。
 *  正文写回而草稿变动历史没记上时提个醒，不算保存失败 */
async function postSave(request: SaveRequest): Promise<void> {
  const res = await fetch("/dataset/save", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(request),
    keepalive: true,
  });
  const data = (await res.json().catch(() => ({}))) as { ok?: boolean; error?: string; historyError?: string };
  if (!res.ok || !data.ok) throw new Error(data.error ?? `HTTP ${res.status}`);
  if (data.historyError) {
    toast.warning(`@${request.page} 已保存，但草稿变动历史没记上：${data.historyError}`, { duration: Infinity });
  }
}

const withoutPage = (edits: Record<number, string>, page: number) => {
  if (!(page in edits)) return edits;
  const { [page]: _drop, ...rest } = edits;
  return rest;
};

/**
 * 当前页的编辑缓冲与自动保存。
 * original：盘上的本页文本（还没取到为 undefined）；put：写盘成功后把内容记进原文缓存，免得再等一次 fetch。
 */
export function usePageAutosave(page: number | undefined, original: string | undefined, put: (page: number, text: string) => void) {
  // 各页还没写盘的缓冲
  const [edits, setEdits] = useState<Record<number, string>>({});
  const [autosave] = useState(() => new Autosave({
    send: postSave,
    onBuffer: (at, content) => setEdits((prev) => ({ ...prev, [at]: content })),
    onSaved: (at, content, buffer) => {
      put(at, content);
      setEdits((prev) => (!(at in prev) ? prev : buffer === null ? withoutPage(prev, at) : { ...prev, [at]: buffer }));
    },
    onDiscard: (at) => setEdits((prev) => withoutPage(prev, at)),
  }));
  /** 编辑器里改缓冲的次数（打字、重置）。格式化的几步各写各的盘，一步写盘期间用户又打了字的话，手里的全文
   *  已经过时：前后各读一次，不一样就停。flush 要等缓冲全部写完才返回，查自动保存的缓冲查不出来 */
  const typed = useRef(0);
  const typedCount = useCallback(() => typed.current, []);

  const text = page !== undefined ? (edits[page] ?? original) : undefined;
  const dirty = page !== undefined && edits[page] !== undefined && edits[page] !== original;
  const saveStatus = useSyncExternalStore(autosave.subscribe, () => autosave.status(page ?? -1));

  const onChange = useCallback((value: string) => {
    if (page === undefined) return;
    autosave.edit(page, value);
    typed.current++;
  }, [autosave, page]);
  /** 编辑器里每步改动的逐处细节 */
  const onDocChange = useCallback((changes: readonly DocChange[]) => {
    if (page !== undefined) autosave.addChanges(page, changes);
  }, [autosave, page]);
  /** 丢弃还没写盘的改动，缓冲回到磁盘上的内容 */
  const reset = useCallback(() => {
    if (page === undefined) return;
    autosave.discard(page);
    typed.current++;
  }, [autosave, page]);

  // ⌘S/Ctrl+S 立即保存（平时不必按）：编辑器聚焦时也生效（区别于 ←/→ 翻页），并拦截浏览器“存储页面”默认行为
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.altKey || e.key.toLowerCase() !== "s") return;
      e.preventDefault();
      if (dirty) void autosave.flush(page);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [autosave, page, dirty]);

  // 写盘失败：同一页只留一条通知，写上后收起
  useEffect(() => {
    if (saveStatus.state !== "error") return;
    toast.error(`@${page} 没保存上：${saveStatus.error}`, {
      id: `autosave:${page}`,
      description: "改动还在编辑器里，稍后自动重试；也可按 ⌘S 立即重试，或点「重置」丢弃。",
      duration: Infinity,
    });
    return () => {
      toast.dismiss(`autosave:${page}`);
    };
  }, [page, saveStatus]);

  // 切走标签页、离开页面前，把还没写盘的改动立即送出；卸载后不再重试
  useEffect(() => {
    // 严格模式下这个 effect 先清一遍再重跑：清的时候卸载过，挂回时必须恢复
    autosave.activate();
    const flush = () => autosave.flushAll();
    const onHide = () => {
      if (document.visibilityState === "hidden") flush();
    };
    window.addEventListener("pagehide", flush);
    document.addEventListener("visibilitychange", onHide);
    return () => {
      window.removeEventListener("pagehide", flush);
      document.removeEventListener("visibilitychange", onHide);
      flush();
      autosave.dispose();
    };
  }, [autosave]);

  // 上次离开页面前没写盘的改动留在 localStorage：交给用户定夺，恢复即自动保存
  const [unsaved, setUnsaved] = useState(() => autosave.unsaved());
  useEffect(() => {
    const pages = Object.keys(unsaved);
    if (pages.length === 0) return;
    toast(`有 ${pages.length} 页改动没保存上`, {
      id: "unsaved-drafts",
      description: `@${pages.join("、@")}（上次离开页面时没写盘）。恢复后立即自动保存，会覆盖这些页现在的文件内容。`,
      duration: Infinity,
      action: {
        label: "恢复",
        onClick: () => {
          for (const [at, content] of Object.entries(unsaved)) autosave.edit(Number(at), content, [], "restore");
          setUnsaved({});
        },
      },
      cancel: {
        label: "丢弃",
        onClick: () => {
          autosave.forget(pages.map(Number));
          setUnsaved({});
        },
      },
    });
    return () => {
      toast.dismiss("unsaved-drafts");
    };
  }, [autosave, unsaved]);

  return { autosave, edits, text, dirty, saveStatus, onChange, onDocChange, reset, typedCount };
}
