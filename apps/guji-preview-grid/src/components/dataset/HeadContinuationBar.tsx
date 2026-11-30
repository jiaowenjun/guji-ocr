// 页首续文提示条：本页开头缺上一页末字头的续文时提示，一键补上。补入走编辑器事务——
// 改动经自动保存写盘，并带自己的事件名记入草稿变动历史；撤销是一步。
import { X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { headNoticeText, planHeadInsertion } from "./head-continuation";
import { useHeadContinuation } from "./use-head-continuation";

export function HeadContinuationBar({
  page, text, loaded, onInsert,
}: {
  page: number | undefined;
  /** 编辑缓冲；还没加载时不查 */
  text: string | undefined;
  loaded: boolean;
  /** 在编辑器里从 from 插入 insert；返回是否已插入 */
  onInsert: (from: number, insert: string) => boolean;
}) {
  const { notice, dismiss } = useHeadContinuation(page, text, loaded);
  if (!notice || text === undefined) return null;
  const plan = planHeadInsertion(text, notice);
  const { title, detail } = headNoticeText(notice);
  return (
    <div
      role="status"
      data-head-continuation={notice.state}
      className="flex items-center gap-2 border-b border-amber-300 bg-amber-50 px-2 py-1 text-xs text-amber-900 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200"
    >
      <span className="min-w-0 flex-1 truncate" title={notice.missing ? `缺的字开头：${notice.missing}` : undefined}>
        {title}
        <span className="text-amber-700 dark:text-amber-300/70"> · {detail}</span>
      </span>
      <Button
        size="sm"
        variant="outline"
        className="h-6 border-amber-400 bg-background px-2 text-xs text-amber-900 dark:text-amber-100"
        disabled={!plan}
        title="把缺的这段字排到本页页首（@页码 行之后）。补入的是站点全文的原文：没有折行，圈注写作全角空格，格式化即可；与原书不同处请对照原图修改"
        onClick={() => {
          if (!plan || !onInsert(plan.from, plan.insert)) return;
          toast.success(`@${page} 已补上页首续文（${title.replace(/^页首缺/, "")}）`);
        }}
      >
        补上
      </Button>
      <Button
        size="sm"
        variant="ghost"
        className="h-6 px-1.5 text-xs text-amber-700 dark:text-amber-300/80"
        aria-label="忽略页首续文提示"
        title="这段不属于本页页首：本页不再提示（换页后重新判定）"
        onClick={dismiss}
      >
        <X data-icon="inline-start" />
        忽略
      </Button>
    </div>
  );
}
