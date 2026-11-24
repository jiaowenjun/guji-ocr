import { useEffect, useState } from "react";
import type { PageEntry } from "./DatasetView";
import { ocrText } from "./ocr-support";

// OCR 只随原图变：按页缓存在模块级，继续编辑或翻回同一页都不重取。
const cache = new Map<number, OcrEvidence>();

export type OcrEvidence = ReturnType<typeof ocrText>;

/** 本页两路已缓存的 OCR 文本（public/dataset/ocr-cache 经 link-dataset.sh 链入）；取不到或缓存不可用时为 undefined。 */
export function useOcrText(entry: PageEntry | undefined, enabled: boolean): OcrEvidence | undefined {
  const page = enabled ? entry?.page : undefined;
  const [result, setResult] = useState<{ page: number; evidence: OcrEvidence } | null>(null);
  const evidence = page !== undefined ? cache.get(page) ?? (result?.page === page ? result.evidence : undefined) : undefined;

  useEffect(() => {
    if (page === undefined || cache.has(page)) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      const read = async (name: string) => {
        try {
          // 文件不存在时开发服务回的是页面自身（index.html），JSON 解析会失败 → null
          const response = await fetch(`/dataset/ocr-cache/${name}`, { cache: "no-store", signal: controller.signal });
          return await response.json();
        } catch {
          return null;
        }
      };
      const stem = String(page).padStart(4, "0");
      const [whole, columns] = await Promise.all([read(`${stem}.json`), read(`columns/${stem}.json`)]);
      if (controller.signal.aborted) return;
      const next = ocrText(whole, columns);
      cache.set(page, next);
      if (cache.size > 64) cache.delete(cache.keys().next().value!);
      setResult({ page, evidence: next });
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [page]);

  return evidence;
}
