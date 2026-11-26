import { useCallback, useEffect, useState } from "react";
import { callPageTool } from "@/lib/page-tool";
import { headNotice, type HeadContinuation } from "./head-continuation";

/** 查之前等的时间（毫秒）。open：打开一页后——上一页最后的改动停止输入 0.4 秒才写盘，
 *  查早了读到的是旧的上一页；recheck：提示还在时缓冲一变，隔这么久重查 */
export const headContinuationDelays = { open: 600, recheck: 500 };

/** 本页页首续文检查（kangxi_page_tool.py head-continuation，只读）。打开一页查一次；
 *  只在提示还在时跟着缓冲重查，页首补上或手改后提示自行收起。查不到就不提示。 */
export function useHeadContinuation(page: number | undefined, text: string | undefined, loaded: boolean) {
  // page 换了旧结果即作废；text 是出这个结果时的本页文本
  const [snap, setSnap] = useState<{ page: number; text: string; result: HeadContinuation } | null>(null);
  const [dismissedPage, setDismissedPage] = useState<number | null>(null);
  const current = page !== undefined && snap?.page === page ? snap : null;
  // 要提示的结果（换了页就不算忽略过）
  const notice = current !== null && dismissedPage !== page ? headNotice(current.result) : null;
  const watching = notice !== null;
  const dismiss = useCallback(() => {
    if (page !== undefined) setDismissedPage(page);
  }, [page]);

  useEffect(() => {
    if (page === undefined || !loaded || text === undefined) return;
    // 这一页还没有结果：立即查。已有结果的只在提示还在、且缓冲变了时重查
    if (current !== null && (!watching || current.text === text)) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      callPageTool<HeadContinuation>({ action: "head-continuation", page, text }, controller.signal)
        .then((result) => {
          if (!controller.signal.aborted) setSnap({ page, text, result });
        })
        .catch(() => {
          /* 查不到就不提示；换页或再改动时会重查 */
        });
    }, current === null ? headContinuationDelays.open : headContinuationDelays.recheck);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [page, loaded, text, current, watching]);

  return { notice, dismiss };
}
