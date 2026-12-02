// 卷部大纲的取数：清单到手后在后台取一次（全书，后端自带缓存），加了页、清单末页变了再取。
// 取不到就当没有——跳页面板和缩略图照常，只是没有卷部；上一次取到的先留用，取到新的再换。
import { useEffect, useState } from "react";
import { callPageTool } from "@/lib/page-tool";
import type { OutlineSegment } from "./page-outline";
import type { PageEntry } from "./page-entry";

/** 后端返回的大纲核一遍形状；不对当没有 */
export function validOutline(value: unknown): OutlineSegment[] | null {
  if (!Array.isArray(value) || value.length === 0) return null;
  let last = 0;
  for (const seg of value as OutlineSegment[]) {
    if (!seg || !Number.isSafeInteger(seg.page) || seg.page <= last || typeof seg.juan !== "string" || typeof seg.radical !== "string")
      return null;
    last = seg.page;
  }
  return value as OutlineSegment[];
}

export function useDatasetOutline(index: readonly PageEntry[] | null): OutlineSegment[] | null {
  const last = index?.[index.length - 1]?.page ?? null;
  const [segments, setSegments] = useState<OutlineSegment[] | null>(null);
  useEffect(() => {
    if (last === null) return;
    const controller = new AbortController();
    callPageTool<{ segments: unknown }>({ action: "dataset-outline" }, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setSegments(validOutline(data.segments));
      })
      .catch(() => {
        if (!controller.signal.aborted) setSegments(null);
      });
    return () => controller.abort();
  }, [last]);
  return segments;
}
