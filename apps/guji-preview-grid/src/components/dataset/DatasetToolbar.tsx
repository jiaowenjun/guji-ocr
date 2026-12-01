// 校对页顶栏（经 portal 注入壳层工具栏插槽）：翻页、页清单、页标签、添加新页、字格开关、字头栏、OCR 结果。
// 只管展示与交互，业务动作由 DatasetView 传入。
import { useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronLeft, ChevronRight, ListFilter, Plus, ScanText } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Separator } from "@/components/ui/separator";
import { callPageTool } from "@/lib/page-tool";
import type { PageContinuation } from "./headwords";
import { HeadwordStrip } from "./HeadwordStrip";
import { LAST_PAGE, PAGE_STATUSES, STATUS_META, statusOf, type PageEntry, type PageStatus } from "./page-entry";

const StatusDot = ({ status, className = "size-1.5" }: { status: PageStatus; className?: string }) => (
  <span className={`inline-block shrink-0 rounded-full ${className} ${STATUS_META[status].dot}`} />
);

/** 页清单下拉：按标签筛选（默认全显；只作用于清单列表，翻页仍在全集循环），点一项跳过去 */
function PageListMenu({ index, idx, title, onGo }: {
  index: readonly PageEntry[];
  idx: number;
  title: string;
  onGo: (i: number) => void;
}) {
  const [filter, setFilter] = useState<ReadonlySet<PageStatus>>(() => new Set(PAGE_STATUSES));
  const counts = useMemo(() => {
    const c: Record<PageStatus, number> = { draft: 0, first: 0, final: 0 };
    for (const p of index) c[statusOf(p)]++;
    return c;
  }, [index]);
  const visible = useMemo(
    () => index.map((p, i) => ({ p, i })).filter(({ p }) => filter.has(statusOf(p))),
    [index, filter],
  );
  const toggle = (status: PageStatus, on: boolean) =>
    setFilter((prev) => {
      const next = new Set(prev);
      if (on) next.add(status);
      else next.delete(status);
      return next;
    });
  const entry = index[idx];

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm">
          {filter.size < PAGE_STATUSES.length ? (
            <ListFilter className="size-3.5 text-amber-600" aria-label="状态筛选生效中" />
          ) : null}
          {entry ? `第 ${idx + 1}/${index.length} 页 · @${entry.page}` : "页码"}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start">
        <DropdownMenuLabel className="flex items-center justify-between gap-3">
          <span>{title} 页清单</span>
          <span className="text-xs font-normal text-muted-foreground">
            {visible.length}/{index.length}
          </span>
        </DropdownMenuLabel>
        <div className="flex items-center gap-1 px-1 pb-1">
          {PAGE_STATUSES.map((s) => (
            <DropdownMenuCheckboxItem
              key={s}
              checked={filter.has(s)}
              onCheckedChange={(checked) => toggle(s, checked)}
              onSelect={(e) => e.preventDefault()} // 切筛选不关菜单
              className="gap-1.5 py-1 pr-6 text-xs"
            >
              <StatusDot status={s} />
              {STATUS_META[s].label}
              <span className="text-muted-foreground">{counts[s]}</span>
            </DropdownMenuCheckboxItem>
          ))}
        </div>
        <DropdownMenuSeparator />
        {visible.map(({ p, i }) => (
          <DropdownMenuItem key={p.page} onClick={() => onGo(i)}>
            <StatusDot status={statusOf(p)} />
            @{p.page} · {STATUS_META[statusOf(p)].label} · {p.image}
          </DropdownMenuItem>
        ))}
        {visible.length === 0 ? (
          <div className="px-2 py-4 text-center text-xs text-muted-foreground">无匹配页：状态已全部滤除</div>
        ) : null}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** 页标签下拉（只写 manifest.json） */
function StatusMenu({ entry, disabled, onSet }: {
  entry: PageEntry | undefined;
  disabled: boolean;
  onSet: (status: PageStatus) => void;
}) {
  const current = statusOf(entry);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" disabled={!entry || disabled}>
          <StatusDot status={current} className="size-2" />
          {STATUS_META[current].label}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start">
        <DropdownMenuLabel>页标签（存 manifest.json）</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {PAGE_STATUSES.map((s) => (
          <DropdownMenuItem key={s} onClick={() => onSet(s)}>
            <StatusDot status={s} />
            {STATUS_META[s].label}
            {entry?.status === s ? " ✓" : ""}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** 「显示OCR结果」：弹窗展示该页 PaddleOCR 识别的 markdown */
function OcrButton({ page }: { page: number | undefined }) {
  const [shown, setShown] = useState<{ page: number; markdown: string } | null>(null);
  const open = async () => {
    if (page === undefined) return;
    try {
      const data = await callPageTool<{ markdown: string | null; hint?: string }>({ action: "ocr-view", page });
      setShown({ page, markdown: data.markdown ?? data.hint ?? "（无内容）" });
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e), { duration: Infinity });
    }
  };
  const close = () => setShown(null);
  return (
    <>
      <Button size="sm" variant="outline" disabled={page === undefined} onClick={open}
        title="弹窗显示该页的 PaddleOCR 识别文本">
        <ScanText data-icon="inline-start" />
        显示OCR结果
      </Button>
      {shown
        ? createPortal(
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-6" onClick={close}>
            <div
              className="bg-background text-foreground max-h-[80vh] w-[560px] max-w-[90vw] overflow-auto rounded-lg border p-4 text-sm shadow-xl"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="mb-2 flex items-center justify-between">
                <span className="font-semibold">PaddleOCR 识别结果 · @{shown.page}</span>
                <Button size="sm" variant="ghost" onClick={close}>关闭</Button>
              </div>
              <pre className="text-muted-foreground whitespace-pre-wrap font-mono text-xs leading-6">{shown.markdown}</pre>
            </div>
          </div>,
          document.body,
        )
        : null}
    </>
  );
}

export interface DatasetToolbarProps {
  index: readonly PageEntry[];
  idx: number;
  /** 数据集名（页清单标题） */
  title: string;
  onGo: (i: number) => void;
  onStep: (delta: number) => void;
  /** 加页（或「格式化并初校」）进行中：加页与改标签都停用——两者都整份重写 manifest.json，同时改会丢掉一方 */
  busy: boolean;
  nextPage: number;
  onAdd: () => void;
  onSetStatus: (status: PageStatus) => void;
  cells: boolean;
  onToggleCells: () => void;
  continuation: PageContinuation | null;
}

export function DatasetToolbar({
  index, idx, title, onGo, onStep, busy, nextPage, onAdd, onSetStatus, cells, onToggleCells, continuation,
}: DatasetToolbarProps) {
  const entry = index[idx];
  return (
    <>
      <div className="flex items-center gap-1">
        <Button variant="outline" size="icon-sm" aria-label="上一页" title="上一页（← 或 Ctrl-P）" onClick={() => onStep(-1)}>
          <ChevronLeft />
        </Button>
        <Button variant="outline" size="icon-sm" aria-label="下一页" title="下一页（→ 或 Ctrl-N）" onClick={() => onStep(1)}>
          <ChevronRight />
        </Button>
      </div>
      <PageListMenu index={index} idx={idx} title={title} onGo={onGo} />
      <StatusMenu entry={entry} disabled={busy} onSet={onSetStatus} />
      <Button size="sm" variant="outline" disabled={busy} title={`直接添加下一页 @${nextPage}（封顶 ${LAST_PAGE}）`} onClick={onAdd}>
        <Plus data-icon="inline-start" />
        {busy ? "添加中…" : "添加新页"}
      </Button>

      <Separator orientation="vertical" className="h-5" />
      <Button size="sm" variant="outline" aria-pressed={cells} onClick={onToggleCells}
        title="显示整页字格：渲染图与原图同开同关。空格高亮始终显示，不受此开关影响">
        字格{cells ? "开" : "关"}
      </Button>

      {/* 字头段并入工具栏：多页字头时随 flex-wrap 换行 */}
      <Separator orientation="vertical" className="h-5" />
      <HeadwordStrip page={entry?.page} continuation={continuation} />

      <div className="ml-auto flex flex-wrap items-center gap-2">
        <OcrButton page={entry?.page} />
      </div>
    </>
  );
}
