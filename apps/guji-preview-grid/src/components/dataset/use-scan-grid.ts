import { useEffect, useState } from "react";
import type { L3Page } from "@/ir/layout3";
import type { PageEntry } from "./page-entry";
import { assertScanGridLayout, type ScanGrid, type FrameStrategy } from "./scan-grid";

// 缓存本次会话里最近的原图；草稿重排只更新渲染侧对照，不改变原图检测。
const cache = new Map<string, ScanGrid>();

export function useScanGrid(entry: PageEntry | undefined, layout: L3Page | undefined, enabled: boolean, frame?: FrameStrategy, source: "site" | "original" = "site") {
  let request = "";
  let layoutError = "";
  try {
    if (enabled && entry && layout?.no === entry.page) {
      assertScanGridLayout(layout);
      request = JSON.stringify({ page: entry.page, rings: true, ...(source === "original" ? { source } : {}), ...(frame ? { frame } : {}) });
    }
  } catch (error) {
    layoutError = error instanceof Error ? error.message : String(error);
  }
  // 随定位／空格／圈注检测算法修订失效，避免热更新后继续显示旧结果。
  const key = `body-grid-v31-original:${entry?.image}:${entry?.width}:${entry?.height}:${request}`;
  // Neural weights may be replaced while the application is running. Re-entry
  // goes to the backend, whose cache fingerprints the actual weight contents.
  const cacheable = !frame || frame === "rules";
  const [result, setResult] = useState<{ key: string; grid?: ScanGrid; error?: string } | null>(null);
  const [retry, setRetry] = useState(0);
  const found = request ? (cacheable ? cache.get(key) : undefined) ?? (result?.key === key ? result.grid : undefined) : undefined;
  // 无小字页（空白页、衬纸、封面、部封面）：服务端已归类，不是失败——对下游等同于「没有字格」
  // （它的大列是空的，纸面几何、提示层、点击定位都按没有字格走），只是不弹状态条
  const noSmallText = found?.kind === "no_small_text";
  const grid = noSmallText ? undefined : found;
  const error = layoutError || (result?.key === key ? result.error : undefined);

  useEffect(() => {
    if (!request || (cacheable && cache.has(key))) return;
    if (!cacheable) setResult(null);
    const controller = new AbortController();
    // 合并切页／开关操作；旧响应不会盖到新原图上。
    const timer = setTimeout(async () => {
      try {
        const response = await fetch("/dataset/scan-grid", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: retry ? JSON.stringify({ ...JSON.parse(request), refresh: true }) : request,
          signal: controller.signal,
        });
        const data = await response.json() as ScanGrid & { ok?: boolean; error?: string };
        if (!response.ok || data.ok !== true) throw new Error(data.error ?? `HTTP ${response.status}`);
        if (source === "original" && data.source?.requested !== source) throw new Error("扫描图与字格来源不一致，请重新识别");
        if (data.kind === "no_small_text" && data.bands.length) throw new Error("无小字页的结果带着大列，请重新识别");
        if (controller.signal.aborted) return;
        if (cacheable) cache.set(key, data);
        if (cache.size > 24) cache.delete(cache.keys().next().value!);
        setResult({ key, grid: data });
      } catch (e) {
        if (!controller.signal.aborted) setResult({ key, error: e instanceof Error ? e.message : String(e) });
      }
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [request, key, retry, cacheable, source]);

  return {
    grid, noSmallText, error, canRetry: Boolean(error && !layoutError),
    retry: () => { cache.delete(key); setResult(null); setRetry((v) => v + 1); },
  };
}

export type ScanGridState = ReturnType<typeof useScanGrid>;
