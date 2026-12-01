// 改清单的动作：添加新页、改页标签，以及「格式化并初校」把格式化、改标签、加页串成一步。
// 加页与改标签都是整份重写 manifest.json，busy 期间两者的入口都停用。
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { callPageTool } from "@/lib/page-tool";
import { FlowTiming } from "@/lib/flow-timing";
import { isValidPage, LAST_PAGE, nextPageOf, STATUS_META, type DatasetIndexData, type PageEntry, type PageStatus } from "./page-entry";

const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));

interface Options {
  index: PageEntry[] | null;
  /** 已取到的各页原文：新页文本取到时加页计时收尾 */
  texts: Record<number, string>;
  /** 用加页响应捎带的清单 */
  apply: (data: DatasetIndexData) => void;
  /** 重读清单 */
  reload: () => void;
  /** 清单里出现这一页后跳过去 */
  jumpTo: (page: number) => void;
}

export function useDatasetActions({ index, texts, apply, reload, jumpTo }: Options) {
  // 添加新页进行中；「格式化并初校」从格式化那一步起就置上（见 advance）：这期间加页、改标签、格式化的入口都停用
  const [busy, setBusy] = useState(false);
  // 进行中的加页计时：加页响应回来后，等清单刷新、新页文本取到再收尾
  const flow = useRef<FlowTiming | null>(null);
  const nextPage = nextPageOf(index);

  // 加页各步的前端耗时：清单里出现新页记一步，新页文本取到再记一步并送出（写 logs/add-timing.jsonl）
  useEffect(() => {
    const running = flow.current;
    if (!running) return;
    if (!running.has("index") && index?.some((p) => p.page === running.page)) running.lap("index");
    if (running.has("index") && running.page in texts) {
      running.lap("text");
      flow.current = null;
      running.send();
    }
  }, [index, texts]);

  /** 添加新页：桥接 kangxi_page_tool.py（sqlite 优先，缺则增量爬取），完成后跳到新页。
   *  响应带回最新清单，不必再读一遍；响应里没有就照旧重读。
   *  setStatus：「格式化并初校」把「本页标签改为初校」并进这一次请求——后端先改标签并落盘，成了再加页。
   *  新页页首接着上一页末字头的余文，取的是盘上的上一页 .gj */
  const addPage = async (n: number, setStatus?: { page: number; to: PageStatus }) => {
    if (!isValidPage(n)) {
      toast.error(`页码应为 1-${LAST_PAGE} 的整数（当前：${n}）`, { duration: Infinity });
      return;
    }
    setBusy(true);
    const notification = toast.loading(`正在添加 @${n}…`);
    // 「格式化并初校」已为这一页开了计时就接着用，否则从点击起算
    const timing = flow.current?.page === n ? flow.current : new FlowTiming(n, "add");
    flow.current = timing;
    try {
      const data = await callPageTool<{
        counts?: { chars: number; unencoded: number; with_text: number };
        summaries?: string[];
        index?: DatasetIndexData;
      }>({ action: "add", page: n, ...(setStatus ? { setStatus } : {}) });
      timing.lap("add"); // 点击到响应返回：网络往返＋Python 进程全程（并进来的改标签也在里面）
      const { counts, summaries } = data;
      if (data.index) apply(data.index);
      else reload();
      jumpTo(n);
      const description = [
        `字头 ${counts?.chars ?? "?"} 个，含释义 ${counts?.with_text ?? "?"}，未编码 ${counts?.unencoded ?? 0}`,
        ...(summaries ?? []),
        setStatus ? `@${setStatus.page} 标签已改为「${STATUS_META[setStatus.to].label}」` : "",
      ].filter(Boolean).join("；");
      toast.success(`已添加 @${n}`, { id: notification, description });
    } catch (e) {
      toast.error(`添加 @${n} 失败`, { id: notification, description: errorText(e), duration: Infinity });
      // 捎带的改标签可能已经落盘、只是加页那一段没成：重读清单，标签按钮照实显示
      if (setStatus) reload();
      timing.lap("add"); // 失败等了多久同样要记
      flow.current = null;
      timing.send(false);
    } finally {
      setBusy(false);
    }
  };

  /** 改页标签（只写 manifest），成功后重新查询清单 */
  const setStatus = async (page: number, to: PageStatus) => {
    try {
      await callPageTool({ action: "status", page, status: to });
      reload();
      toast.success(`@${page} 标签已改为「${STATUS_META[to].label}」`);
    } catch (e) {
      toast.error(errorText(e), { duration: Infinity });
    }
  };

  /** 「格式化并初校」：收尾的三件事一步做完，前一件成了才做下一件——格式化并写盘 → 标签改为「初校」→ 添加新页。
   *  后两步并进一次加页请求：后端先改标签并落盘，成了再加页。
   *  新页页首接着本页末字头的余文，加页时读的是盘上的本页：format 没写上（返回 false）就停下，不改标签、不加页。
   *  改标签没成功也不加页——加完就翻到新页去了，这一步没做成没人看见。
   *  从格式化起就置 busy：三步里加页、改标签、格式化的入口都不再响应，连点两下不会加出两页 */
  const advance = async (page: number | undefined, format: () => Promise<boolean>) => {
    if (busy || page === undefined) return;
    setBusy(true);
    const timing = new FlowTiming(nextPage, "advance");
    flow.current = timing;
    try {
      if (!(await format())) {
        flow.current = null; // 没走到加页：这份计时没有对照的 add 记录，不送
        return;
      }
      timing.lap("format");
      await addPage(nextPage, { page, to: "first" });
    } finally {
      setBusy(false);
    }
  };

  return { busy, nextPage, addPage, setStatus, advance };
}
