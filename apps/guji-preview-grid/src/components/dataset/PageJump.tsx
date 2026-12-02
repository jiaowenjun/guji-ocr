// 跳页：触发器只显示当前页码；面板里输入页码回车跳转，或直接去上一个／下一个草稿页、按卷 › 部找页、回到最近离开的页。
// 替代原来整份页清单的下拉（上千项没法找）。打开：点触发器，或 Ctrl+G（见 useJumpShortcut）。
// 关闭后焦点回到打开前的地方——编辑器里按 Ctrl+G 跳完页，光标还在新页的编辑器里；点了面板外面关的，焦点留给点的那里。
// 卷部大纲（outline）在后台取，没到或取不到时面板照常用，只是宽缩略图上没有卷名和刻度、没有「卷 › 部」那两行。
import { useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { ChevronDown, ChevronLeft, ChevronRight } from "lucide-react";
import { cn } from "cn";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { findStatus, PAGE_STATUSES, parsePageInput, STATUS_META, statusOf, type PageEntry, type PageStatus } from "./page-entry";
import { describePage, fitLabels, juanAt, juansOf, juanTicks, locate, partLabel, type OutlineSegment } from "./page-outline";
import { PageMinimap } from "./PageMinimap";

const DRAFTS: ReadonlySet<PageStatus> = new Set(["draft"]);
/** 面板里那条宽缩略图的宽度：面板 360px 减去左右内边距 */
const PANEL_STRIP = 336;

/** 当前编辑区（CodeMirror 里可聚焦的那一层） */
const findEditor = () => document.querySelector<HTMLElement>(".cm-editor .cm-content");

export const StatusDot = ({ status, className = "size-1.5" }: { status: PageStatus; className?: string }) => (
  <span className={`inline-block shrink-0 rounded-full ${className} ${STATUS_META[status].dot}`} />
);

export function PageJump({ index, idx, recent, outline, open, onOpenChange, onGo }: {
  index: readonly PageEntry[];
  idx: number;
  /** 显式跳转离开过的页，最近的在前 */
  recent: readonly number[];
  /** 卷部大纲；没到或取不到为 null */
  outline: readonly OutlineSegment[] | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onGo: (i: number) => void;
}) {
  const entry = index[idx];
  const trigger = useRef<HTMLButtonElement>(null);
  /** 打开前焦点在哪（关了回去）；焦点在编辑器里时另记一笔——换页后编辑器是重建的，元素本身留不住 */
  const returnTo = useRef<HTMLElement | null>(null);
  const returnToEditor = useRef(false);
  /** 这次是点了面板外面关的 */
  const outside = useRef(false);
  /** 等编辑器渲染出来再聚焦的那一笔（见 focusEditorWhenReady） */
  const pendingFocus = useRef<{ observer: MutationObserver; timer: number } | null>(null);
  useEffect(() => () => {
    pendingFocus.current?.observer.disconnect();
    clearTimeout(pendingFocus.current?.timer);
  }, []);
  /**
   * 焦点给编辑器。编辑器按页重建：跳去的页文本还没取到时它根本没渲染（那一栏显示「正在加载」），
   * 面板关掉这一刻找不到可聚焦的元素，就盯着文档等它出来再给；等太久（3 秒）或期间点了别处就算了。
   */
  const focusEditorWhenReady = () => {
    const now = findEditor();
    if (now) {
      now.focus();
      return;
    }
    const observer = new MutationObserver(() => {
      const el = findEditor();
      if (!el) return;
      stop();
      el.focus();
    });
    const pending = { observer, timer: 0 };
    const stop = () => {
      observer.disconnect();
      clearTimeout(pending.timer);
      if (pendingFocus.current === pending) pendingFocus.current = null;
    };
    pending.timer = window.setTimeout(stop, 3000);
    pendingFocus.current = pending;
    observer.observe(document.body, { childList: true, subtree: true });
  };
  const go = (i: number) => {
    if (i !== idx) onGo(i);
    onOpenChange(false);
  };
  return (
    <Popover open={open} onOpenChange={onOpenChange}>
      <PopoverTrigger asChild>
        <Button
          ref={trigger}
          variant="outline"
          size="sm"
          className="tabular-nums"
          title={entry ? `跳页（Ctrl+G）· 第 ${idx + 1} / ${index.length} 页` : "页码"}
        >
          {entry ? `@${entry.page}` : "页码"}
          <ChevronDown data-icon="inline-end" />
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        className="w-[360px] p-3"
        onOpenAutoFocus={() => {
          returnTo.current = document.activeElement as HTMLElement | null;
          returnToEditor.current = !!returnTo.current?.closest(".cm-editor");
        }}
        onInteractOutside={() => {
          outside.current = true;
        }}
        onCloseAutoFocus={(e) => {
          const el = returnTo.current;
          const inEditor = returnToEditor.current;
          returnTo.current = null;
          returnToEditor.current = false;
          if (outside.current) {
            outside.current = false;
            e.preventDefault();
            return;
          }
          // 默认是把焦点给触发器；打开前焦点在别处（如编辑器）就回到那里。跳走了页，原来的编辑器元素已经不在了
          if (inEditor && !el?.isConnected) {
            e.preventDefault();
            focusEditorWhenReady();
            return;
          }
          if (el && el !== trigger.current && el.isConnected) {
            e.preventDefault();
            el.focus();
          }
        }}
      >
        {entry ? <JumpPanel index={index} idx={idx} recent={recent} outline={outline} onGo={go} /> : null}
      </PopoverContent>
    </Popover>
  );
}

function JumpPanel({ index, idx, recent, outline, onGo }: {
  index: readonly PageEntry[];
  idx: number;
  recent: readonly number[];
  outline: readonly OutlineSegment[] | null;
  /** 跳过去并关面板；传当前页只关 */
  onGo: (i: number) => void;
}) {
  const current = index[idx];
  const first = index[0].page;
  const last = index[index.length - 1].page;
  const positions = useMemo(() => new Map(index.map((p, i) => [p.page, i] as const)), [index]);
  const [query, setQuery] = useState(String(current.page));
  // 面板开着时翻了页（加了页），输入框跟着换成新的当前页
  const [shownFor, setShownFor] = useState(current.page);
  if (shownFor !== current.page) {
    setQuery(String(current.page));
    setShownFor(current.page);
  }
  const typed = parsePageInput(query);
  const target = typed === null ? undefined : positions.get(typed);
  /** 这一页所在的卷部，接在说明后面（「· 卯集中 · 心部」）；没有大纲就什么都不接 */
  const suffix = (page: number) => {
    const part = locate(outline, page);
    return part ? ` · ${partLabel(part)}` : "";
  };
  /** 提示行：能跳就说跳到哪，不能就说为什么 */
  const hint = query.trim() === ""
    ? `输入页码，回车跳转（@${first}–@${last}）`
    : typed === null ? "请输入页码"
    : target === undefined ? `@${typed} 不在清单内（@${first}–@${last}）`
    : target === idx ? `已在 @${typed}${suffix(typed)}`
    : `回车跳到 @${typed} · ${STATUS_META[statusOf(index[target])].label}${suffix(typed)}`;
  const canJump = target !== undefined;

  const bump = (delta: number) => {
    setQuery(String(Math.min(Math.max((typed ?? current.page) + delta, first), last)));
  };
  const onKeyDown = (e: ReactKeyboardEvent<HTMLInputElement>) => {
    if (e.nativeEvent.isComposing) return;
    if (e.key === "Enter") {
      if (target !== undefined) onGo(target);
    } else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
      e.preventDefault(); // 光标别在输入框里跳来跳去
      bump((e.key === "ArrowUp" ? 1 : -1) * (e.shiftKey ? 10 : 1));
    }
  };

  const counts = useMemo(() => {
    const c: Record<PageStatus, number> = { draft: 0, first: 0, final: 0 };
    for (const p of index) c[statusOf(p)]++;
    return c;
  }, [index]);
  const prevDraft = findStatus(index, idx, -1, DRAFTS);
  const nextDraft = findStatus(index, idx, 1, DRAFTS);

  // 卷 › 部：清单范围里的卷，和正在看的那一卷下面的部。默认看当前页所在的卷；点了别的卷就看那一卷，翻页后跟着换回去
  const juans = useMemo(() => (outline ? juansOf(outline, first, last) : []), [outline, first, last]);
  const ticks = useMemo(() => juanTicks(juans, positions), [juans, positions]);
  const labels = useMemo(() => fitLabels(juans, positions, PANEL_STRIP, index.length), [juans, positions, index.length]);
  const describe = useMemo(
    () => (outline ? (entry: PageEntry) => describePage(entry, STATUS_META[statusOf(entry)].label, outline) : undefined),
    [outline],
  );
  const here = outline ? locate(outline, current.page) : null;
  const currentJuan = juanAt(juans, current.page);
  /** 点过的那一卷，连同点它时所在的页——翻了页就不再算 */
  const [picked, setPicked] = useState<{ name: string; at: number } | null>(null);
  const shownJuan = (picked?.at === current.page ? juans.find((j) => j.name === picked.name) : undefined) ?? currentJuan;
  const recentItems = recent
    .map((page) => ({ page, i: positions.get(page) }))
    .filter((r): r is { page: number; i: number } => r.i !== undefined && r.i !== idx);

  return (
    <div className="space-y-2.5 text-sm">
      <div className="flex items-center gap-2">
        <label htmlFor="page-jump-input" className="text-muted-foreground">跳到</label>
        <span className="flex h-7 items-center gap-0.5 rounded-[min(var(--radius-md),12px)] border border-border bg-background px-2 focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/50 dark:border-input dark:bg-input/30">
          <span className="text-muted-foreground" aria-hidden>@</span>
          <input
            id="page-jump-input"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={onKeyDown}
            onFocus={(e) => e.currentTarget.select()}
            inputMode="numeric"
            autoComplete="off"
            spellCheck={false}
            className="w-14 bg-transparent tabular-nums outline-hidden"
          />
        </span>
        <span className="text-muted-foreground ml-auto text-xs tabular-nums">@{first}–@{last} · {index.length} 页</span>
      </div>
      <div className={cn("text-xs", canJump ? "text-muted-foreground" : "text-destructive")} aria-live="polite">{hint}</div>

      {/* 宽缩略图：卷界刻度，下面标卷名 */}
      <PageMinimap index={index} idx={idx} onGo={onGo} width={PANEL_STRIP} ticks={ticks} labels={labels} describe={describe} />

      {juans.length > 0 ? (
        <div className="space-y-1 text-xs">
          <div className="flex items-start gap-1">
            <span className="text-muted-foreground w-14 shrink-0 leading-6">卷 › 部</span>
            <div className="flex max-h-[6.5rem] flex-wrap content-start gap-1 overflow-y-auto">
              {juans.map((j) => (
                <Button
                  key={j.first}
                  size="xs"
                  variant={j.name === shownJuan?.name ? "secondary" : "ghost"}
                  title={`${j.name} · 清单里 @${j.first}–@${j.last}`}
                  onClick={() => setPicked({ name: j.name, at: current.page })}
                >
                  {j.name}
                </Button>
              ))}
            </div>
          </div>
          {shownJuan ? (
            <div className="flex items-start gap-1">
              <span className="text-muted-foreground w-14 shrink-0 leading-6">{shownJuan.name}</span>
              <div className="flex max-h-[6.5rem] flex-wrap content-start gap-1 overflow-y-auto">
                {shownJuan.parts.map((part) => {
                  const i = positions.get(part.page);
                  if (i === undefined) return null;
                  const at = here?.juan === part.juan && here.radical === part.radical;
                  return (
                    <Button
                      key={part.page}
                      size="xs"
                      variant={at ? "secondary" : "outline"}
                      title={`${part.radical}部 · 清单里自 @${part.page}`}
                      onClick={() => onGo(i)}
                    >
                      {part.radical}部
                    </Button>
                  );
                })}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      <div className="flex gap-1">
        <Button variant="outline" size="sm" className="tabular-nums" disabled={prevDraft < 0} onClick={() => onGo(prevDraft)}>
          <ChevronLeft data-icon="inline-start" />
          上一个草稿{prevDraft >= 0 ? ` @${index[prevDraft].page}` : ""}
        </Button>
        <Button variant="outline" size="sm" className="tabular-nums" disabled={nextDraft < 0} onClick={() => onGo(nextDraft)}>
          下一个草稿{nextDraft >= 0 ? ` @${index[nextDraft].page}` : ""}
          <ChevronRight data-icon="inline-end" />
        </Button>
      </div>

      <div className="flex items-center gap-1 text-xs">
        <span className="text-muted-foreground w-14 shrink-0">最近位置</span>
        {recentItems.length ? recentItems.map(({ page, i }) => (
          <Button
            key={page}
            size="xs"
            variant="secondary"
            className="tabular-nums"
            title={`回到 @${page} · ${STATUS_META[statusOf(index[i])].label}`}
            onClick={() => onGo(i)}
          >
            <StatusDot status={statusOf(index[i])} />
            @{page}
          </Button>
        )) : <span className="text-muted-foreground">跳转离开的页记在这里</span>}
      </div>

      <div className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        {PAGE_STATUSES.map((s) => (
          <span key={s} className="inline-flex items-center gap-1"><StatusDot status={s} />{STATUS_META[s].label} {counts[s]}</span>
        ))}
        <span className="ml-auto whitespace-nowrap">↑↓ 微调 · Shift ×10 · Esc 关闭</span>
      </div>
    </div>
  );
}
