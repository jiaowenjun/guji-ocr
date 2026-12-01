// 校对页的数据来源：页清单（只读 API）与各页 .gj 原文缓存。
import { useCallback, useEffect, useRef, useState } from "react";
import { callPageTool } from "@/lib/page-tool";
import type { DatasetConfig } from "@/datasets/config";
import { resolveDatasetIndexConfig } from "@/datasets/kangxi";
import { stem, type DatasetIndexData, type PageEntry } from "./page-entry";

/** 当前 manifest 页清单及配置 */
export function useDatasetIndex() {
  const [state, setState] = useState<{ config: DatasetConfig | null; index: PageEntry[] | null; error: string | null }>(
    { config: null, index: null, error: null },
  );
  const [reloadKey, setReloadKey] = useState(0);
  /** 不重读清单，直接用一次请求捎带回来的（加页的响应里有） */
  const apply = useCallback((data: DatasetIndexData) => {
    setState({ config: resolveDatasetIndexConfig(data.config, data.source), index: data.pages, error: null });
  }, []);
  useEffect(() => {
    let alive = true;
    callPageTool<DatasetIndexData>({ action: "dataset-index" })
      .then((data) => {
        // 配置不合法会在这里抛错，归到读取失败
        const config = resolveDatasetIndexConfig(data.config, data.source);
        if (alive) setState({ config, index: data.pages, error: null });
      })
      .catch((e: unknown) => {
        if (alive) setState((prev) => ({ ...prev, error: e instanceof Error ? e.message : String(e) }));
      });
    return () => {
      alive = false;
    };
  }, [reloadKey]);
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);
  return { ...state, reload, apply };
}

/** 各页 .gj 原文缓存；ensure() 缺失即取（含预取），失败页可重试 */
export function useDatasetText() {
  const [texts, setTexts] = useState<Record<number, string>>({});
  const textsRef = useRef(texts);
  const pending = useRef(new Set<number>());
  const put = useCallback((page: number, text: string) => {
    textsRef.current = { ...textsRef.current, [page]: text };
    setTexts(textsRef.current);
  }, []);
  const ensure = useCallback((pages: readonly number[]) => {
    for (const page of pages) {
      if (page in textsRef.current || pending.current.has(page)) continue;
      pending.current.add(page);
      fetch(`/dataset/annotations/${stem(page)}.gj`)
        .then((r) => (r.ok ? r.text() : Promise.reject(new Error(String(r.status)))))
        .then((text) => put(page, text))
        .catch(() => {
          pending.current.delete(page);
        });
    }
  }, [put]);
  return { texts, ensure, put };
}
