// 单页校对区：光标与尺寸状态留在三栏内部，数据集工具栏只响应文本和业务操作。
// 预览层（圈注、缺 *、页尾待核）见 use-page-previews，纸面几何见 paper-geometry；这里管联动与三栏布局。
// 原图侧的版框定位/重新识别经标题栏插槽上移到壳层工具栏（状态仍留在这里）。
// 不随手加 hook：hook 一变，热更新会重挂校对区（光标、撤销历史都丢）。按钮动作每次点击现算。
import { useCallback, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";
import { ScrollArea } from "@/components/ui/scroll-area";
import { GujiEditor, type GujiEditorHandle } from "@/components/editor/GujiEditor";
import type { DocChange } from "@/components/editor/changes";
import type { InlineHint } from "@/components/editor/inline-hints";
import { useContentSize } from "@/hooks/use-content-size";
import { getPageFrame } from "@/ir/page-frame";
import { bandCursorTarget, buildCharIndex, charCursorTarget, charHighlightAt, highlightAt } from "@/ir/linkage";
import type { CharHighlight } from "@/ir/types";
import type { DatasetConfig } from "@/datasets/config";
import type { SaveStatus } from "./autosave";
import type { RingHint } from "./circled-labels";
import { COMMENT_MARK, planComment } from "./comment-out";
import { EditorToolbar } from "./EditorToolbar";
import { HeadContinuationBar } from "./HeadContinuationBar";
import { planHeadingInsertion } from "./insert-heading";
import { cellKey, type MissingStarHint } from "./missing-stars";
import { stem, type PageEntry } from "./page-entry";
import { paperGeometry } from "./paper-geometry";
import type { ConfirmedPreviews } from "./preview-confirm";
import { useRegisterInfo } from "./register-info";
import { ringKey } from "./ring-previews";
import { activeCellRect } from "./scan-grid";
import { ScanGridOverlay, ScanGridStatus } from "./ScanGridOverlay";
import { ScanHintLayer } from "./ScanHintLayer";
import { ScanImage } from "./ScanImage";
import { ScanRingLayer } from "./ScanRingLayer";
import { StarHintedMatrix } from "./StarHintedMatrix";
import { tailKey, type TailHint } from "./tail-hint";
import { planTitleMarks } from "./title-marks";
import { layoutText, usePagePreviews } from "./use-page-previews";
import { useScanGrid } from "./use-scan-grid";

const SAVE_SHORTCUT_HINT = /Mac|iPod|iPhone|iPad/.test(navigator.platform) ? "⌘S" : "Ctrl+S";
/** 编辑器栏表头里「未保存」的几种情形：自动保存进行中，或没写上（带上原因） */
const unsavedLabel = (status: SaveStatus) =>
  status.state === "error" ? `未保存：${status.error}` : status.state === "saved" ? "未保存" : "未保存 · 自动保存中…";

/** 三栏之一：可拖动宽度的面板，顶上一行表头 */
function Column({ defaultSize, header, children }: { defaultSize: number; header: ReactNode; children: ReactNode }) {
  return (
    <ResizablePanel defaultSize={defaultSize} minSize={20}>
      <div className="flex h-full flex-col">
        {/* 单行截断：折行会让各栏头部行数不一，破坏左右栏滚动区顶边的对齐基准 */}
        <div className="text-muted-foreground bg-background/60 border-b px-3 py-1 text-xs whitespace-nowrap overflow-hidden text-ellipsis">
          {header}
        </div>
        {children}
      </div>
    </ResizablePanel>
  );
}

export function DatasetWorkspace({
  entry, config, text, originalLoaded, dirty, saveStatus, cells,
  editorTheme, onChange, onDocChange, onReset, onFormat, onAdvance, busy,
  toolbarSlot,
}: {
  entry?: PageEntry;
  config: DatasetConfig | null;
  text?: string;
  originalLoaded: boolean;
  /** 缓冲与磁盘上的文本不一致（还没写盘，或没写上） */
  dirty: boolean;
  /** 自动保存的状态：写盘在途时不动缓冲 */
  saveStatus: SaveStatus;
  /** 字格开关：渲染图与原图的格线同开同关。空格高亮常开，不设开关 */
  cells: boolean;
  editorTheme: "light" | "dark";
  onChange: (text: string) => void;
  /** 编辑器里每步改动的逐处细节（随自动保存记入草稿变动历史） */
  onDocChange?: (changes: readonly DocChange[]) => void;
  onReset: () => void;
  /** 格式化。给了 confirmed 是这一页还有预览（未录的圈注、缺的 *）：先把它们都补上（见 format-page.ts） */
  onFormat: (confirmed?: ConfirmedPreviews) => void;
  /** 「格式化并初校」：与「格式化」同样先补预览，再由宿主依次写盘、改标签、加页，前一步成了才做下一步 */
  onAdvance: (confirmed?: ConfirmedPreviews) => void;
  /** 宿主里加页相关的一串步骤在跑（「格式化并初校」的三步，或单独的「添加新页」）。期间格式化的两个入口（按钮、
   *  Ctrl-⌥-F）都停用：加页读的是盘上的本页，格式化会重写它 */
  busy: boolean;
  /** 壳层标题栏插槽（useToolbarSlot）：版框定位/重新识别经 portal 上移显示；插槽元素由宿主传入，
   *  本组件不另设 hook 取它 */
  toolbarSlot?: HTMLElement | null;
}) {
  const page = entry?.page;
  // 每次文本更新只解析一次；布局、overlay 与联动共享同一份 IR。
  // ID 按结构位置生成，不能把新文本的高亮套到延迟更新的旧布局上。
  const layout = useMemo(() => layoutText(text ?? "", config), [text, config]);
  // 网格识别常开——光标字格描边需要大列锚点，与字格开关解耦，识别结果按页缓存
  const scanGrid = useScanGrid(entry, layout.pages[0], true, undefined, "original");
  const grid = scanGrid.grid;
  const previews = usePagePreviews({ page, text, config, layout, grid });
  const { shown, shownPage, scanPage, dismiss } = previews;
  // 书脑下半格（卷名、部首、余画、页码）：原书只在偶数页印，奇数页不查
  const registerInfo = useRegisterInfo(page, text, previews.registerText, originalLoaded);

  // ---- 编辑器 ↔ 渲染列联动（渲染图排的那份文本的 src 偏移；定位回编辑器时换算成真实偏移） ----
  const [cursor, setCursor] = useState<number | null>(null);
  const editorRef = useRef<GujiEditorHandle>(null);
  const cursorAt = cursor === null ? cursor : shown.map.at(cursor);
  // 单字联动：charIndex 随文本重建（词法产物），光标移动只做二分定位
  const charIndex = useMemo(() => buildCharIndex(shown.doc), [shown.doc]);
  const highlight = useMemo(
    () => ({ ...highlightAt(shown.doc, cursorAt), char: charHighlightAt(charIndex, shown.text, cursorAt) }),
    [shown.doc, charIndex, shown.text, cursorAt],
  );
  // 原图侧光标字格描边：网格定位成功且当前渲染页即本页时才有坐标可映射
  const scanActive = useMemo(
    () => (grid && scanPage ? activeCellRect(scanPage, highlight.char) : null),
    [grid, scanPage, highlight.char],
  );
  /** 渲染图上的偏移 → 编辑器里定位 */
  const reveal = useCallback((target: number | null) => {
    if (target !== null) editorRef.current?.revealPosition(shown.map.back(target));
  }, [shown.map]);
  const onBandClick = useCallback(
    (p: number, i: number) => reveal(bandCursorTarget(shown.doc, shown.text, p, i)),
    [reveal, shown.doc, shown.text],
  );
  const onCharDoubleClick = useCallback(
    (char: CharHighlight) => reveal(charCursorTarget(charIndex, shown.text, char)),
    [reveal, charIndex, shown.text],
  );

  // ---- 提示：左键补上（不确定的补在区间开头）；右键删除提示——只是不再显示，不动文本 ----
  const onStarHint = useCallback((hint: MissingStarHint) => {
    editorRef.current?.insertText(hint.insertAt, "*".repeat(hint.count));
  }, []);
  // 标签读不出时补 #( )，光标落进括号里等用户填；已经补过空的 #( ) 就只把光标放回去
  const onRingHint = useCallback((hint: RingHint) => {
    const editor = editorRef.current;
    if (hint.insertAt === null || !editor) return;
    if (hint.open) { editor.revealPosition(hint.caret ?? hint.insertAt); return; }
    editor.insertText(hint.insertAt, hint.insert);
    if (hint.ring.label === null || hint.withheld) editor.revealPosition(hint.caret ?? hint.insertAt + hint.insert.length);
  }, []);
  const onTailHint = useCallback((hint: TailHint) => {
    editorRef.current?.insertText(hint.replaceFrom, hint.insert, undefined, { to: hint.replaceTo, caret: hint.caret });
  }, []);
  const dismissStar = useCallback((hint: MissingStarHint) => dismiss(cellKey(hint.scan)), [dismiss]);
  const dismissRing = useCallback((hint: RingHint) => dismiss(ringKey(hint.ring)), [dismiss]);
  const dismissTail = useCallback((hint: TailHint) => dismiss(tailKey(hint.cell)), [dismiss]);
  const dismissInline = useCallback((hint: InlineHint) => { if (hint.id !== undefined) dismiss(hint.id); }, [dismiss]);

  // ---- 编辑器工具栏的动作（每次点击现算） ----
  // 格式化之前先把页上的预览逐个确认掉；工具栏按钮与 Ctrl-⌥-F 走同一个入口
  const format = () => {
    if (!busy) onFormat(previews.confirmPreviews());
  };
  /** 「格式化并初校」：预览与「格式化」同样先补上，写盘、改标签、加页由宿主依次做 */
  const advance = () => {
    if (!busy) onAdvance(previews.confirmPreviews());
  };
  // 工具栏「注释」：光标到行尾、或选区（起点到首行行尾，其后每行行首）改成注释 //：（往哪里插见 comment-out.ts）。
  // 全文与选区取编辑器此刻的状态；走编辑器事务，多行也是一步、撤销一次还原。光标到行尾已经是注释的只提示
  const comment = () => {
    const editor = editorRef.current;
    const snap = editor?.snapshot();
    if (!editor || !snap) return;
    const plan = planComment(snap.doc, snap.from, snap.to);
    if (plan.kind === "skip") {
      toast(`@${page} ${plan.reason}`);
      return;
    }
    editor.insertTextAt(plan.inserts, COMMENT_MARK, plan.caret, "input.comment");
  };
  // 工具栏「《》→【】」（书名号归一化）：本页成对的书名号换成书名框（逐处方案见 title-marks.ts；不成对的不动，提示里报数）。
  // 全文取编辑器此刻的状态；走编辑器事务，整页一次换完、撤销一次还原。光标留在原处。没有可换的只提示
  const titleMarks = () => {
    const editor = editorRef.current;
    const snap = editor?.snapshot();
    if (!editor || !snap) return;
    const plan = planTitleMarks(snap.doc);
    if (plan.kind === "skip") {
      toast(`@${page} ${plan.reason}`);
      return;
    }
    editor.replaceAt(plan.ops, "input.title-marks");
    toast.success(`@${page} 《》→【】 ${plan.count} 处${plan.left ? `；${plan.left} 个不成对的《》没换` : ""}`);
  };
  // 插入部题行：按钮只在真能插时出现（页首第一个字头是部首、前面还没有标题行），点击即插入
  const heading = text !== undefined ? planHeadingInsertion(text) : null;
  const insertHeading = heading?.kind === "insert"
    ? () => {
      editorRef.current?.insertText(heading.from, heading.insert, "input.heading");
      toast.success(`@${page} 已插入标题行 ${heading.line}`);
    }
    : undefined;
  // 页首续文：补入走编辑器事务（自动保存、记入历史）
  const insertContinuation = (from: number, insert: string) => {
    const editor = editorRef.current;
    if (!editor) return false;
    editor.insertText(from, insert, "input.head-continuation");
    return true;
  };

  // ---- 尺寸：原图列内容宽高 → 显示宽 → 渲染 unit（同宽联动） ----
  const [loadedScan, setLoadedScan] = useState<{ page: number; width: number; height: number }>();
  const scanSize = loadedScan?.page === page ? loadedScan : grid ?? entry;
  const { ref: scanRef, width: scanWidth, height: scanHeight } = useContentSize<HTMLDivElement>();
  // 纸面本身顶天立地撑满渲染列视口（minHeight = 视口高 − p-2×2）
  const { ref: scrollVPRef, height: scrollVPH } = useContentSize<HTMLDivElement>();
  const frame = shownPage ? getPageFrame(shownPage) : null;
  const cols = frame?.cols ?? 0;
  const rows = frame?.rows ?? 0;
  const { displayWidth, unit, paper } = paperGeometry({
    config, page, entry, scanSize, grid, viewport: { width: scanWidth, height: scanHeight }, cols, rows, register: registerInfo,
  });

  return (
    <>
      {/* 原图侧的版框定位/重新识别上移壳层标题栏：portal 追加在宿主工具栏之后（靠右端），省掉原图栏头下的一窄行 */}
      {toolbarSlot && createPortal(
        <>
          <Button size="sm" variant="outline" onClick={scanGrid.retry}
            title="丢弃缓存的本页网格（字格/空格/圈注）检测结果，重新识别">
            重新识别
          </Button>
          {grid?.source?.fallback_reason === "plain-spread" ? <span className="text-xs text-muted-foreground">本页保留站点扫描图</span> : null}
        </>,
        toolbarSlot,
      )}
      <ResizablePanelGroup orientation="horizontal" className="min-h-0 flex-1">
        {/* 三栏默认宽度 2:2:3（原图:渲染:编辑器），可拖动调整 */}
        <Column
          defaultSize={28.5}
          header={<>原图 · {entry?.image} · {scanSize ? `${scanSize.width}×${scanSize.height}` : ""} · 显示宽 {displayWidth}px</>}
        >
          <div ref={scanRef} className="min-h-0 flex-1 overflow-auto bg-neutral-100 p-2 dark:bg-neutral-900">
            {entry ? (
              <ScanImage
                width={displayWidth}
                src={`/dataset/scan-image/${entry.page}.jpg`}
                onSize={(width, height) => setLoadedScan({ page: entry.page, width, height })}
                alt={`康熙字典 第 ${page} 页扫描图`}
                grid={grid}
                page={scanPage}
                onCharDoubleClick={onCharDoubleClick}
              >
                <ScanGridOverlay state={scanGrid} cells={cells} active={scanActive} />
                {grid ? (
                  <ScanHintLayer grid={grid} hints={previews.starHints} onHint={onStarHint} onDismiss={dismissStar} />
                ) : null}
                {grid?.rings?.length ? (
                  <ScanRingLayer grid={grid} hints={previews.rings} onHint={onRingHint} onDismiss={dismissRing} />
                ) : null}
              </ScanImage>
            ) : null}
          </div>
        </Column>

        <ResizableHandle withHandle />

        <Column
          defaultSize={28.5}
          header={<>矩阵 · {cols / (shownPage?.config.smallColumnsPerBand ?? 1)} 大列 × {rows / (shownPage?.config.largeRows ?? 1)} 大字格 · 字格 {unit.toFixed(1)}px · 与原图版框对齐</>}
        >
          <ScrollArea className="min-h-0 flex-1" ref={scrollVPRef}>
            <div className="relative flex justify-center p-2">
              {entry && !grid ? <ScanGridStatus state={scanGrid} label="空格对照" /> : null}
              {shown.pages.length > 0 ? (
                <StarHintedMatrix
                  pages={shown.pages}
                  starHints={previews.starHints}
                  starCells={previews.marks.stars}
                  onStarHint={onStarHint}
                  onStarDismiss={dismissStar}
                  ringHints={previews.rings}
                  ringCells={previews.marks.rings?.cells ?? []}
                  onRingHint={onRingHint}
                  onRingDismiss={dismissRing}
                  tailHints={previews.tailHints}
                  onTailHint={onTailHint}
                  onTailDismiss={dismissTail}
                  overlays={shown.doc.overlays}
                  ghosts={previews.marks.rings?.circles}
                  rules={false}
                  cells={cells}
                  blankCells={previews.blankCells}
                  highlight={highlight}
                  onBandClick={onBandClick}
                  onCharDoubleClick={onCharDoubleClick}
                  paper={{ ...paper, minHeight: Math.max(0, scrollVPH - 16) }}
                />
              ) : (
                <div className="text-muted-foreground flex h-96 flex-col items-center justify-center gap-2 text-sm">
                  <p>尚未解析出页面</p>
                  <p className="text-xs">编辑器内容需以 @页码 行开头</p>
                </div>
              )}
            </div>
          </ScrollArea>
        </Column>

        <ResizableHandle withHandle />

        <Column
          defaultSize={43}
          header={<>
            .gj 编辑器 · @{page} ·{" "}
            {dirty ? (
              <span title={`改动还在编辑器里，没写到磁盘上。停止输入片刻即自动保存；${SAVE_SHORTCUT_HINT} 立即保存`}>
                {unsavedLabel(saveStatus)}
              </span>
            ) : originalLoaded ? "与数据集一致" : "加载中…"}
          </>}
        >
          <EditorToolbar
            loaded={text !== undefined}
            canFormat={saveStatus.state !== "saving" && !busy}
            canReset={dirty && saveStatus.state !== "saving"}
            onFormat={format}
            onAdvance={advance}
            onComment={comment}
            onTitleMarks={titleMarks}
            onInsertHeading={insertHeading}
            onReset={onReset}
          />
          {/* 页首续文：本页开头缺上一页末字头的续文时提示 */}
          <HeadContinuationBar page={page} text={text} loaded={originalLoaded} onInsert={insertContinuation} />
          <div className="min-h-0 flex-1 overflow-hidden">
            {text !== undefined ? (
              // 按页重建：撤销历史不跨页，翻页后撤销不会把上一页的全文回填进这一页
              <GujiEditor
                key={page}
                value={text}
                onChange={onChange}
                onDocChange={onDocChange}
                theme={editorTheme}
                onCursor={setCursor}
                ref={editorRef}
                onFormat={format}
                hints={previews.inlineHints}
                onDismissHint={dismissInline}
              />
            ) : (
              <div className="text-muted-foreground flex h-full items-center justify-center text-sm">
                正在加载 {stem(page ?? 0)}.gj…
              </div>
            )}
          </div>
        </Column>
      </ResizablePanelGroup>
    </>
  );
}
