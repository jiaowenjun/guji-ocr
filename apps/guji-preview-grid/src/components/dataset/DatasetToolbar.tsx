// 校对页顶栏（经 portal 注入壳层工具栏插槽）：翻页、跳页（页码、缩略图、卷部）、页标签、添加新页、字格开关、字头栏、OCR 结果。
// 只管展示与交互，业务动作由 DatasetView 传入。
import { useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronLeft, ChevronRight, Plus, ScanText } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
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
import { PageJump, StatusDot } from "./PageJump";
import { PageMinimap } from "./PageMinimap";
import { describePage, juansOf, juanTicks, type OutlineSegment } from "./page-outline";
import { LAST_PAGE, PAGE_STATUSES, STATUS_META, statusOf, type PageEntry, type PageStatus } from "./page-entry";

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
  /** 显式跳转离开过的页（最近位置），最近的在前 */
  recent: readonly number[];
  /** 卷部大纲（后台取的）；没到或取不到为 null */
  outline: readonly OutlineSegment[] | null;
  /** 跳页面板开着；Ctrl+G 打开 */
  jumpOpen: boolean;
  onJumpOpenChange: (open: boolean) => void;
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
  index, idx, recent, outline, jumpOpen, onJumpOpenChange, onGo, onStep, busy, nextPage, onAdd, onSetStatus, cells, onToggleCells,
  continuation,
}: DatasetToolbarProps) {
  const entry = index[idx];
  // 窄缩略图上的卷界刻度；悬停说明带上卷部
  const ticks = useMemo(() => {
    if (!outline || index.length === 0) return undefined;
    const positions = new Map(index.map((p, i) => [p.page, i] as const));
    return juanTicks(juansOf(outline, index[0].page, index[index.length - 1].page), positions);
  }, [outline, index]);
  const describe = useMemo(
    () => (outline ? (p: PageEntry) => describePage(p, STATUS_META[statusOf(p)].label, outline) : undefined),
    [outline],
  );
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
      <PageJump
        index={index} idx={idx} recent={recent} outline={outline} open={jumpOpen} onOpenChange={onJumpOpenChange} onGo={onGo}
      />
      <PageMinimap index={index} idx={idx} onGo={onGo} ticks={ticks} describe={describe} />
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
