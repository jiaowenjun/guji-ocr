// 单页校对区：光标与尺寸状态留在三栏内部，数据集工具栏只响应文本和业务操作。
// 原图侧的版框定位/重新识别经标题栏插槽上移到壳层工具栏（状态仍留在这里）。
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { CheckCheck, Heading, MessageSquareText, SquareTerminal, Wand2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";
import { ScrollArea } from "@/components/ui/scroll-area";
import { GujiEditor, type GujiEditorHandle } from "@/components/editor/GujiEditor";
import type { DocChange } from "@/components/editor/changes";
import type { SaveStatus } from "@/components/dataset/autosave";
import { useVimMode } from "@/hooks/use-vim-mode";
import type { InlineHint } from "@/components/editor/inline-hints";
import { getPageFrame } from "@/ir/page-frame";
import { gj2ir } from "@/ir/gj2ir";
import { applyBookLayout } from "@/ir/document-layout";
import { layout3 } from "@/ir/layout3";
import { bandCursorTarget, buildCharIndex, charCursorTarget, charHighlightAt, highlightAt } from "@/ir/linkage";
import type { CharHighlight } from "@/ir/types";
import { resolvePageScan, type DatasetConfig } from "@/datasets/config";
import type { PageEntry } from "./DatasetView";
import { HeadContinuationBar } from "./HeadContinuationBar";
import { StarHintedMatrix } from "./StarHintedMatrix";
import { ScanGridOverlay, ScanGridStatus } from "./ScanGridOverlay";
import { ScanHintLayer } from "./ScanHintLayer";
import { ScanImage } from "./ScanImage";
import { ScanRingLayer } from "./ScanRingLayer";
import { useScanGrid } from "./use-scan-grid";
import { useCrawlStrokes } from "./crawl-entries";
import { planHeadingInsertion } from "./insert-heading";
import { COMMENT_MARK, planComment } from "./comment-out";
import { activeCellRect, compareBlankCells } from "./scan-grid";
import { thickFrame } from "./thick-frame";
import { leafNumber, useRegisterInfo } from "./register-info";
import { cellKey, findMissingStars, hintTitle, type MissingStarHint } from "./missing-stars";
import { resolveRings, type RingHint } from "./circled-labels";
import { ringHintsFor, ringStrokeHeads } from "./ring-strokes";
import { liftRings, ringInlineHint, ringKey, ringPreview, ringShown, starCells, starPreview, through } from "./ring-previews";
import { acceptPreviews, type ConfirmedPreviews } from "./preview-confirm";
import { findTailHint, tailKey } from "./tail-hint";

const SAVE_SHORTCUT_HINT = /Mac|iPod|iPhone|iPad/.test(navigator.platform) ? "⌘S" : "Ctrl+S";
/** 编辑器栏表头里「未保存」的几种情形：自动保存进行中，或没写上（带上原因） */
const unsavedLabel = (status: SaveStatus) =>
  status.state === "error" ? `未保存：${status.error}` : status.state === "saved" ? "未保存" : "未保存 · 自动保存中…";
const stem = (page: number) => String(page).padStart(4, "0");
/** 右键删除的提示，按原图格记；只属于记下时的那一页 */
interface Dismissed { page: number | undefined; cells: ReadonlySet<string> }
const NO_CELLS: ReadonlySet<string> = new Set();
/** 字头余画查询失败后的重试间隔（毫秒）；用完仍失败，落点拿不准的数字圈就一直不给数字 */
const RING_RETRIES = [1000, 3000, 9000];
/** 「插入标题行」只在真能插时出现：页首第一个字头是部首、前面还没有标题行。
 *  每次渲染现算（一页几十行，开销可忽略），不另设 hook——hook 一变，热更新会重挂校对区 */
const headingInsertable = (text: string | undefined) => text !== undefined && planHeadingInsertion(text).kind === "insert";

/** 量取元素内容宽高（跟随面板拖动/窗口缩放）；回调 ref 模式：
 *  元素挂到 state 后才建立 ResizeObserver，规避挂载时序与节点重建问题 */
function useContentSize<T extends HTMLElement>() {
  const [el, setEl] = useState<T | null>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useEffect(() => {
    if (!el) return;
    // 兜底初始尺寸：本环境（IAB/WKWebView）冷加载时 RO 的首次回调偶发丢失，
    // rAF 里主动量一次 content box；标签页不被绘制时 rAF 也会暂停，
    // 再加一次延时重读（后台标签页定时器仍触发）；RO 后续变化照常接管
    const read = () => {
      const cs = getComputedStyle(el);
      setSize({
        width: el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight),
        height: el.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom),
      });
    };
    const raf = requestAnimationFrame(read);
    const timer = setTimeout(read, 1200);
    const ro = new ResizeObserver(([entry]) =>
      setSize({ width: entry.contentRect.width, height: entry.contentRect.height }),
    );
    ro.observe(el);
    return () => {
      cancelAnimationFrame(raf);
      clearTimeout(timer);
      ro.disconnect();
    };
  }, [el]);
  return { ref: setEl, ...size };
}

function ColumnHeader({ children }: { children: ReactNode }) {
  // 单行截断：折行会让各栏头部行数不一，破坏左右栏滚动区顶边的对齐基准
  return (
    <div className="text-muted-foreground bg-background/60 border-b px-3 py-1 text-xs whitespace-nowrap overflow-hidden text-ellipsis">
      {children}
    </div>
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
  /** 格式化。给了 confirmed 是这一页还有预览（未录的圈注、缺的 *）：先把它们都补上（见 format） */
  onFormat: (confirmed?: ConfirmedPreviews) => void;
  /** 「格式化并初校」：与「格式化」同样先补预览，再由宿主依次写盘、改标签、加页，前一步成了才做下一步 */
  onAdvance: (confirmed?: ConfirmedPreviews) => void;
  /** 宿主里加页相关的一串步骤在跑（「格式化并初校」的三步，或单独的「添加新页」）。期间格式化的两个入口（按钮、
   *  Ctrl-⌥-F）都停用：加页读的是盘上的本页，格式化会重写它 */
  busy: boolean;
  /** 壳层标题栏插槽（useToolbarSlot）：版框定位/重新识别经 portal 上移显示；插槽元素由宿主传入，
   *  本组件不另设 hook 取它——hook 一变，热更新会重挂校对区 */
  toolbarSlot?: HTMLElement | null;
}) {
  const page = entry?.page;
  // vim 模式开关只属于编辑器：状态留在三栏内部，不经 DatasetView 透传
  const vimMode = useVimMode();
  // 每次文本更新只解析一次；布局、overlay 与联动共享同一份 IR。
  // ID 按结构位置生成，不能把新文本的高亮套到延迟更新的旧布局上。
  const irDoc = useMemo(() => {
    const parsed = gj2ir(text ?? "");
    return config ? applyBookLayout(parsed, config.layout) : parsed;
  }, [text, config]);
  const laidPages = useMemo(() => config ? layout3(irDoc) : [], [irDoc, config]);
  // 空格高亮常开、与格线无关；网格识别常开——光标字格描边需要大列锚点，
  // 与字格开关解耦，识别结果按页缓存。
  const scanGrid = useScanGrid(entry, laidPages[0], true, undefined, "original");
  // 书脑下半格（卷名、部首、余画、页码）：原书只在偶数页印，奇数页不查
  const registerInfo = useRegisterInfo(page, text, originalLoaded);
  const [loadedScan, setLoadedScan] = useState<{ page: number; width: number; height: number }>();
  const scanSize = loadedScan?.page === page ? loadedScan : scanGrid.grid ?? entry;
  // 右键删除的提示：同一原图格在继续编辑后不再出现，换页即清
  const [dismissed, setDismissed] = useState<Dismissed>({ page: undefined, cells: NO_CELLS });
  const dismissedCells = dismissed.page === page ? dismissed.cells : NO_CELLS;
  // 原图圈注 → 转写里对应的圈注（整页阅读序对齐，不随光标变化）；未录的左键补 #(标签)，只改编辑缓冲
  const ringBase = useMemo(() => {
    const current = laidPages[0];
    return scanGrid.grid?.rings?.length && current?.no === page ? resolveRings(irDoc, current, scanGrid.grid, text ?? "") : [];
  }, [irDoc, laidPages, page, scanGrid.grid, text]);
  // 圈内数字 = 所标字头的余画：读不出的标签按它补，读出的与它核对，落点拿不准的在候选字头里按它选。
  // 每个待补的圈可能标的字头（落点拿不准时候选都算）一次子进程查完
  const ringHeadsKey = useMemo(() => [...ringStrokeHeads(ringBase)].join(""), [ringBase]);
  const ringHeads = useMemo(() => new Set([...ringHeadsKey]), [ringHeadsKey]);
  const { result: ringStrokes, retry: retryRingStrokes } = useCrawlStrokes(ringHeads);
  const ringFailed = ringStrokes.status === "error";
  // 查询失败按间隔自动重试。重试的次数跟着要查的字头清单一起存：清单换了，计数自然从头来
  const [ringRetry, setRingRetry] = useState({ key: "", count: 0 });
  const ringRetries = ringRetry.key === ringHeadsKey ? ringRetry.count : 0;
  useEffect(() => {
    if (!ringFailed || ringRetries >= RING_RETRIES.length) return;
    const timer = setTimeout(() => {
      setRingRetry((prev) => ({ key: ringHeadsKey, count: (prev.key === ringHeadsKey ? prev.count : 0) + 1 }));
      retryRingStrokes();
    }, RING_RETRIES[ringRetries]);
    return () => clearTimeout(timer);
  }, [ringFailed, ringRetries, retryRingStrokes, ringHeadsKey]);
  const ringHints = useMemo(() => {
    const current = laidPages[0];
    if (!scanGrid.grid?.rings?.length || current?.no !== page) return [];
    // 余画还没查到（查询未返回或失败）：落点拿不准的数字圈先不给数字
    return ringHintsFor(irDoc, current, scanGrid.grid, text ?? "", ringStrokes.status === "ready" ? ringStrokes.data?.strokes ?? null : null);
  }, [irDoc, laidPages, page, scanGrid.grid, text, ringStrokes]);
  const visibleRings = useMemo(
    () => (dismissedCells.size ? ringHints.filter((hint) => hint.done || !dismissedCells.has(ringKey(hint.ring))) : ringHints),
    [ringHints, dismissedCells],
  );
  // 渲染图排的不是当前文本，而是「把未录的圈注、缺的 * 都补上之后」的页面：圈注各占一个大字格、* 各占一个小字格，
  // 后面的字顺次下移，与补上之后的版面一致，确认时版面不再跳动（ring-previews.ts）。假文本只给渲染图用：
  // 光标定位、页尾候选字、空格对照都在它上面算，再换算回真实偏移；编辑器与原图侧的提示用的仍是真实偏移。
  // 没有要补的就排当前文本本身。分两层：先补圈注，缺 * 的对齐在它上面做，再补 *。
  const first = useMemo(() => {
    const rings = ringPreview(text ?? "", visibleRings);
    if (!rings || !config) return { rings, doc: irDoc, pages: laidPages, text: text ?? "" };
    const doc = applyBookLayout(gj2ir(rings.text), config.layout);
    return { rings, doc, pages: layout3(doc), text: rings.text };
  }, [text, visibleRings, config, irDoc, laidPages]);
  // 原图空格 → 转写缺 * 的位置（阅读序对齐，不随光标变化）；点提示只改编辑缓冲，保存交给自动保存。
  // 对齐在补了圈注的那层文本上做，落点记两套：真实文本的（编辑器、原图侧、点击都用它）和那层文本的（补进渲染图用）
  const found = useMemo(() => {
    const current = first.pages[0];
    if (!(scanGrid.grid && current?.no === page)) return [];
    return findMissingStars(first.doc, current, scanGrid.grid, first.text);
  }, [first, page, scanGrid.grid]);
  const stars = useMemo(() => {
    const kept = dismissedCells.size ? found.filter((hint) => !dismissedCells.has(cellKey(hint.scan))) : found;
    const real = first.rings ? (pos: number) => first.rings!.back(pos) : (pos: number) => pos;
    return {
      hints: kept.map((hint) => ({ ...hint, insertAt: real(hint.insertAt), rangeEnd: real(hint.rangeEnd) })),
      preview: starPreview(first.text, kept),
    };
  }, [found, dismissedCells, first]);
  // 渲染图排的页面：再补上 *。rings 是圈注预览在最外层文本里的位置；map 是最外层文本与真实文本的换算
  const shown = useMemo(() => {
    const second = stars.preview;
    if (!second || !config) return { doc: first.doc, pages: first.pages, text: first.text, rings: first.rings, stars: null, map: through(first.rings, null) };
    const doc = applyBookLayout(gj2ir(second.text), config.layout);
    return { doc, pages: layout3(doc), text: second.text, rings: first.rings ? liftRings(first.rings, second) : null, stars: second, map: through(first.rings, second) };
  }, [first, stars.preview, config]);
  const shownDoc = shown.doc, shownPages = shown.pages, shownText = shown.text, shownPage = shownPages[0];
  const blankCells = useMemo(() => {
    const current = shownPage;
    return scanGrid.grid && current?.no === page
      ? new Map([[current, compareBlankCells(current, scanGrid.grid)]]) : undefined;
  }, [scanGrid.grid, shownPage, page]);
  const frame = shownPage ? getPageFrame(shownPage) : null;
  const cols = frame?.cols ?? 0;
  // 页尾待核：页尾（最左大列的底部）留着原图有墨、渲染为空的红格时，把库文邻文的第一字预先画在第一格上；
  // 左键补到页尾（注释行保持在最后），右键删除提示。每次渲染现算（一行注释、一列红格），不另设 hook——
  // 加了热更新会重挂校对区
  // 红格取自渲染图排的那一页；「注释行之后已补几字」只认真补进去的，所以文本用没补 * 的那一层，替换范围再换算回真实文本
  const tailPage = shownPage;
  const tailFound = tailPage && tailPage.no === page ? findTailHint(tailPage, blankCells?.get(tailPage), first.text) : null;
  const tailReal = tailFound && first.rings ? { ...tailFound, replaceFrom: first.rings.back(tailFound.replaceFrom), replaceTo: first.rings.back(tailFound.replaceTo) } : tailFound;
  const tailHint = tailReal && !dismissedCells.has(tailKey(tailReal.cell)) ? tailReal : null;
  // 预览的圈注与 * 在渲染图上的格，以及只为排版补进去、不画环的那些带圈大字
  const marks = useMemo(() => ({
    rings: shown.rings && shownPage ? ringShown(shown.rings, shownPage, shownDoc) : null,
    stars: shown.stars && shownPage ? starCells(shown.stars, shownPage, shownDoc) : [],
  }), [shown, shownPage, shownDoc]);
  // 编辑器里的预览：缺 * 的位置画 *，未录的圈注在插入位置画 #(标签)。缺 * 在前：同一位置只能画一个标记时它优先
  const inlineHints = useMemo(() => [
    ...stars.hints.map((hint) => ({
      id: cellKey(hint.scan), pos: hint.insertAt, title: hintTitle(hint), insert: "*".repeat(hint.count), uncertain: !hint.certain,
    })),
    ...visibleRings.flatMap((hint) => { const inline = ringInlineHint(hint); return inline ? [inline] : []; }),
  ], [stars.hints, visibleRings]);

  // 格式化之前先把页上的预览逐个确认掉——先圈注、后缺的 *——格式化在都补上之后的文本上做：圈注各占一个大字格、* 各占
  // 一个小字格，折行分列要算上它们。与逐个左键的结果相同（每补一个按新文本重算，见 acceptPreviews）；右键删除过的预览不补。
  // 工具栏按钮与 Ctrl-⌥-F 走这一个入口。每次点击现算，不另设 hook——加了热更新会重挂校对区
  /** 一份文本上的圈注提示，与上面当前文本的 ringHints 同一套计算，去掉右键删除过的 */
  const ringHintsOf = (source: string): RingHint[] => {
    const grid = scanGrid.grid;
    if (!grid?.rings?.length) return [];
    const doc = config ? applyBookLayout(gj2ir(source), config.layout) : gj2ir(source);
    const current = layout3(doc)[0];
    if (current?.no !== page) return [];
    const hints = ringHintsFor(doc, current, grid, source, ringStrokes.status === "ready" ? ringStrokes.data?.strokes ?? null : null);
    return dismissedCells.size ? hints.filter((hint) => hint.done || !dismissedCells.has(ringKey(hint.ring))) : hints;
  };
  /** 一份文本上的缺 * 提示，与上面渲染图那一层同一套计算（偏移就是这份文本的），去掉右键删除过的 */
  const starHintsOf = (source: string): MissingStarHint[] => {
    const grid = scanGrid.grid;
    if (!grid) return [];
    const doc = config ? applyBookLayout(gj2ir(source), config.layout) : gj2ir(source);
    const current = layout3(doc)[0];
    if (current?.no !== page) return [];
    const hints = findMissingStars(doc, current, grid, source);
    return dismissedCells.size ? hints.filter((hint) => !dismissedCells.has(cellKey(hint.scan))) : hints;
  };
  /** 页上的预览都补上（见上）；没有要补的返回 undefined */
  const confirmPreviews = (): ConfirmedPreviews | undefined => {
    const confirmed = text === undefined ? undefined : acceptPreviews(text, visibleRings, ringHintsOf, starHintsOf);
    return confirmed && (confirmed.rings.count || confirmed.stars.count) ? confirmed : undefined;
  };
  const format = () => {
    if (busy) return;
    onFormat(confirmPreviews());
  };
  /** 「格式化并初校」：预览与「格式化」同样先补上，写盘、改标签、加页由宿主依次做 */
  const advance = () => {
    if (busy) return;
    onAdvance(confirmPreviews());
  };

  // ---- 编辑器 ↔ 渲染列联动（渲染图排的那份文本的 src 偏移；定位回编辑器时换算成真实偏移） ----
  const [cursor, setCursor] = useState<number | null>(null);
  const editorRef = useRef<GujiEditorHandle>(null);
  const cursorAt = cursor === null ? cursor : shown.map.at(cursor);
  // 单字联动：charIndex 随文本重建（词法产物），光标移动只做二分定位
  const charIndex = useMemo(() => buildCharIndex(shownDoc), [shownDoc]);
  const highlight = useMemo(
    () => ({
      ...highlightAt(shownDoc, cursorAt),
      char: charHighlightAt(charIndex, shownText, cursorAt),
    }),
    [shownDoc, charIndex, shownText, cursorAt],
  );
  // 原图侧光标字格描边：网格定位成功且当前渲染页即本页时才有坐标可映射
  const scanActive = useMemo(
    () => scanGrid.grid && shownPage?.no === page ? activeCellRect(shownPage, highlight.char) : null,
    [scanGrid.grid, shownPage, page, highlight.char],
  );
  const onBandClick = useCallback(
    (p: number, i: number) => {
      const target = bandCursorTarget(shownDoc, shownText, p, i);
      if (target !== null) editorRef.current?.revealPosition(shown.map.back(target));
    },
    [shownDoc, shownText, shown.map],
  );
  const onCharDoubleClick = useCallback(
    (char: CharHighlight) => {
      const target = charCursorTarget(charIndex, shownText, char);
      if (target !== null) editorRef.current?.revealPosition(shown.map.back(target));
    },
    [charIndex, shownText, shown.map],
  );
  // 标记：左键补上（不确定的补在区间开头）；右键删除提示——只是不再显示，不动文本
  const onScanHint = useCallback((hint: MissingStarHint) => {
    editorRef.current?.insertText(hint.insertAt, "*".repeat(hint.count));
  }, []);
  const dismissCell = useCallback((cell: string) => {
    setDismissed((prev) => {
      const cells = new Set(prev.page === page ? prev.cells : []);
      cells.add(cell);
      return { page, cells };
    });
  }, [page]);
  const dismissScanHint = useCallback((hint: MissingStarHint) => dismissCell(cellKey(hint.scan)), [dismissCell]);
  const dismissInlineHint = useCallback((hint: InlineHint) => { if (hint.id !== undefined) dismissCell(hint.id); }, [dismissCell]);
  const dismissRing = useCallback((hint: RingHint) => dismissCell(ringKey(hint.ring)), [dismissCell]);
  // 插入部题行：按钮只在真能插时出现（见 headingInsertable），点击即插入
  const insertHeading = useCallback(() => {
    if (text === undefined) return;
    const plan = planHeadingInsertion(text);
    if (plan.kind !== "insert") return;
    editorRef.current?.insertText(plan.from, plan.insert, "input.heading");
    toast.success(`@${page} 已插入标题行 ${plan.line}`);
  }, [text, page]);
  // 工具栏「注释」：光标到行尾、或选区（起点到首行行尾，其后每行行首）改成注释 //：（往哪里插见 comment-out.ts）。
  // 全文与选区取编辑器此刻的状态；走编辑器事务，多行也是一步、撤销一次还原。光标到行尾已经是注释的只提示。
  // 每次点击现算，不另设 hook——加了热更新会重挂校对区
  const comment = () => {
    const editor = editorRef.current;
    if (!editor) return;
    const snap = editor.snapshot();
    if (!snap) return;
    const plan = planComment(snap.doc, snap.from, snap.to);
    if (plan.kind === "skip") {
      toast(`@${page} ${plan.reason}`);
      return;
    }
    editor.insertTextAt(plan.inserts, COMMENT_MARK, plan.caret, "input.comment");
  };
  // 标签读不出时补 #( )，光标落进括号里等用户填；已经补过空的 #( ) 就只把光标放回去
  const onRingHint = useCallback((hint: RingHint) => {
    if (hint.insertAt === null) return;
    if (hint.open) { editorRef.current?.revealPosition(hint.caret ?? hint.insertAt); return; }
    editorRef.current?.insertText(hint.insertAt, hint.insert);
    if (hint.ring.label === null || hint.withheld) editorRef.current?.revealPosition(hint.caret ?? hint.insertAt + hint.insert.length);
  }, []);
  // 渲染 unit 对齐版框内容宽（而非整图宽），矩阵视图下渲染页宽 = frameWidth

  // 原图列内容宽高 → 显示宽 → 渲染 unit（同宽联动）
  const { ref: scanRef, width: scanWidth, height: scanHeight } = useContentSize<HTMLDivElement>();
  // 始终按原图高度适配视口
  const displayWidth =
    scanSize && scanHeight > 0
      ? Math.floor((scanHeight * scanSize.width) / scanSize.height) // 向下取整，避免 1px 溢出触发滚动条
      : Math.max(200, scanWidth);
  // 等比纸边：渲染列包一层与扫描同尺寸的"纸"，内容区对齐版框
  const scan = config ? resolvePageScan(config, page ?? 0) : null;
  const legacyMargin = scan?.margin ?? { left: 0, right: 0, top: 0, bottom: 0 };
  const measured = scanGrid.grid;
  const scanMargin = measured ? {
    left: Math.max(0, measured.bands[7][0]),
    right: Math.max(0, measured.width - measured.bands[0][2]),
    top: measured.bands.reduce((sum, band) => sum + band[1], 0) / 8,
    bottom: measured.height - measured.bands.reduce((sum, band) => sum + band[3], 0) / 8,
  } : {
    left: legacyMargin.left * (scanSize?.width ?? 0) / (entry?.width || 1),
    right: legacyMargin.right * (scanSize?.width ?? 0) / (entry?.width || 1),
    top: legacyMargin.top * (scanSize?.height ?? 0) / (entry?.height || 1),
    bottom: legacyMargin.bottom * (scanSize?.height ?? 0) / (entry?.height || 1),
  };
  const scanScale = scanSize ? displayWidth / scanSize.width : 0;
  const paperPad = {
    left: scanMargin.left * scanScale,
    right: scanMargin.right * scanScale,
    top: scanMargin.top * scanScale,
    bottom: scanMargin.bottom * scanScale,
  };
  const frameWidth = displayWidth - paperPad.left - paperPad.right;

  // 纸面纵向：上 padding = 版框上边距等比值（内容顶边对齐版框上沿）；
  // 纸面本身顶天立地撑满渲染列视口（minHeight = 视口高 − p-2×2）。
  // 矩阵行高纵向微调：unit 由宽度反推（正方形格），行数 × unit 比版框内容高矮约 6%，
  // 行高单独放大到 版框内容高 ÷ 行数（--guji-unit-v），文字填满版框、底部无空白；
  // 列宽不变，左右版框对齐不受影响
  const { ref: scrollVPRef, height: scrollVPH } = useContentSize<HTMLDivElement>();
  const frameContentH = scanSize
    ? (scanSize.height - scanMargin.top - scanMargin.bottom) * scanScale
    : 0;
  const unit = cols > 0 ? (frameWidth - 2) / cols : 25;
  const matrixRows = frame?.rows ?? 0;
  // 固定整页行轨：短列不会被拉高；超高列仍裁剪并挂 m-over-mark 红条警示。
  const unitV = matrixRows > 0 ? frameContentH / matrixRows : unit;
  // 内容框外的版框粗线、书脑里的线框和鱼尾：与原图同一比例，竖线在书脑对侧（thick-frame.ts），
  // 书脑栏宽固定为一个小列列宽。
  // 保留站点图的 plain 开（书衣、衬纸）是整开、没有半叶边栏，不画
  const frameLines = measured?.source?.fallback_reason === "plain-spread" ? undefined : thickFrame(page ?? 0, displayWidth, unit);
  // 书脑栏宽固定为一个小列列宽，量出来的纸边却时宽时窄：把书脑那一侧的纸边改成列宽、纸宽随之微调，
  // 栏正好贴到页面边缘（内容框不动，另一侧纸边不动）
  const registerSide = frameLines?.register ? (frameLines.side === "right" ? "left" : "right") : null;
  const paperPadding = registerSide ? { ...paperPad, [registerSide]: unit } : paperPad;
  const paperWidth = displayWidth - paperPad.left - paperPad.right + paperPadding.left + paperPadding.right;
  // 下半格四项（卷名、部首、余画、页码）来自 register-info（本页文本 + 前面各页）；奇数页 registerInfo
  // 为 null，下半格不画（原书奇数页不印）
  const frameWithRegister: typeof frameLines = frameLines && registerInfo
    ? {
      ...frameLines,
      register: frameLines.register && {
        ...frameLines.register,
        lower: {
          juan: registerInfo.juan ?? "",
          radical: registerInfo.radical,
          strokes: registerInfo.strokes,
          leaf: registerInfo.leaf === null ? null : leafNumber(registerInfo.leaf),
        },
      },
    }
    : frameLines;

  return (
    <>
      {/* 原图侧的版框定位/重新识别上移壳层标题栏：portal 追加在宿主工具栏之后（靠右端），省掉原图栏头下的一窄行 */}
      {toolbarSlot && createPortal(
        <>
          <Button size="sm" variant="outline" onClick={scanGrid.retry}
            title="丢弃缓存的本页网格（字格/空格/圈注）检测结果，重新识别">
            重新识别
          </Button>
          {scanGrid.grid?.source?.fallback_reason === "plain-spread" ? <span className="text-xs text-muted-foreground">本页保留站点扫描图</span> : null}
        </>,
        toolbarSlot,
      )}
      <ResizablePanelGroup orientation="horizontal" className="min-h-0 flex-1">
      {/* 三栏默认宽度 2:2:3（原图:渲染:编辑器），可拖动调整 */}
      <ResizablePanel defaultSize={28.5} minSize={20}>
        <div className="flex h-full flex-col">
          <ColumnHeader>
            原图 · {entry?.image} · {scanSize ? `${scanSize.width}×${scanSize.height}` : ""} · 显示宽 {displayWidth}px
          </ColumnHeader>
          <div ref={scanRef} className="min-h-0 flex-1 overflow-auto bg-neutral-100 p-2 dark:bg-neutral-900">
            {entry ? (
              <ScanImage
                width={displayWidth}
                src={`/dataset/scan-image/${entry.page}.jpg`}
                onSize={(width, height) => setLoadedScan({ page: entry.page, width, height })}
                alt={`康熙字典 第 ${page} 页扫描图`}
                grid={scanGrid.grid}
                page={shownPage?.no === page ? shownPage : undefined}
                onCharDoubleClick={onCharDoubleClick}
              >
                <ScanGridOverlay state={scanGrid} cells={cells} active={scanActive} />
                {scanGrid.grid ? (
                  <ScanHintLayer grid={scanGrid.grid} hints={stars.hints} onHint={onScanHint} onDismiss={dismissScanHint} />
                ) : null}
                {scanGrid.grid?.rings?.length ? (
                  <ScanRingLayer grid={scanGrid.grid} hints={visibleRings} onHint={onRingHint} onDismiss={dismissRing} />
                ) : null}
              </ScanImage>
            ) : null}
          </div>
        </div>
      </ResizablePanel>

      <ResizableHandle withHandle />

      <ResizablePanel defaultSize={28.5} minSize={20}>
        <div className="flex h-full flex-col">
          <ColumnHeader>
            矩阵 · {cols / (shownPage?.config.smallColumnsPerBand ?? 1)} 大列 × {(frame?.rows ?? 0) / (shownPage?.config.largeRows ?? 1)} 大字格 · 字格 {unit.toFixed(1)}px · 与原图版框对齐
          </ColumnHeader>
          <ScrollArea className="min-h-0 flex-1" ref={scrollVPRef}>
            <div className="relative flex justify-center p-2">
              {entry && !scanGrid.grid ? <ScanGridStatus state={scanGrid} label="空格对照" /> : null}
              {shownPages.length > 0 ? (
                <StarHintedMatrix
                  pages={shownPages}
                  starHints={stars.hints}
                  starCells={marks.stars}
                  onStarHint={onScanHint}
                  onStarDismiss={dismissScanHint}
                  ringHints={visibleRings}
                  ringCells={marks.rings?.cells ?? []}
                  onRingHint={onRingHint}
                  onRingDismiss={dismissRing}
                  tailHint={tailHint}
                  onTailHint={(hint) => editorRef.current?.insertText(hint.replaceFrom, hint.insert, undefined, { to: hint.replaceTo, caret: hint.caret })}
                  onTailDismiss={(hint) => dismissCell(tailKey(hint.cell))}
                  overlays={shownDoc.overlays}
                  ghosts={marks.rings?.circles}
                  rules={false}
                  cells={cells}
                  blankCells={blankCells}
                  highlight={highlight}
                  onBandClick={onBandClick}
                  onCharDoubleClick={onCharDoubleClick}
                  paper={{
                    width: paperWidth,
                    minHeight: Math.max(0, scrollVPH - 16),
                    padding: paperPadding,
                    background: scan?.background,
                    unit,
                    unitV,
                    frame: frameWithRegister,
                  }}
                />
              ) : (
                <div className="text-muted-foreground flex h-96 flex-col items-center justify-center gap-2 text-sm">
                  <p>尚未解析出页面</p>
                  <p className="text-xs">编辑器内容需以 @页码 行开头</p>
                </div>
              )}
            </div>
          </ScrollArea>
        </div>
      </ResizablePanel>

      <ResizableHandle withHandle />

      <ResizablePanel defaultSize={43} minSize={20}>
        <div className="flex h-full flex-col">
          <ColumnHeader>
            .gj 编辑器 · @{page} ·{" "}
            {dirty ? (
              <span title={`改动还在编辑器里，没写到磁盘上。停止输入片刻即自动保存；${SAVE_SHORTCUT_HINT} 立即保存`}>
                {unsavedLabel(saveStatus)}
              </span>
            ) : originalLoaded ? "与数据集一致" : "加载中…"}
          </ColumnHeader>
          {/* 编辑器工具栏：作用于 .gj 源码的快捷操作（改动自动保存；重置丢弃没写到磁盘的改动） */}
          <div className="flex flex-wrap items-center gap-2 border-b px-2 py-1">
            <Button
              size="sm"
              variant="outline"
              disabled={text === undefined || saveStatus.state === "saving" || busy}
              onClick={format}
              title="先自动补上未录圈注的预览和缺的 *，再规范化为校对标准写法并自动保存：<U+xxxx>编号→实际字符；空格→*（行首半角空格逐个占格，行内半角连续空格合并为一个）；按语 ◎→〇；#（X）→#(X)；括号内 z→增、数字→汉字；#(X 补右括号；同行重复 # 合并、行首逗号回贴前行大字；按流式＋均式自动折行分列，保留 $ 强制换列；正文排到第 9 大列及以后的部分截去；快捷键 Ctrl-⌥-F"
            >
              <Wand2 data-icon="inline-start" />
              格式化
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={text === undefined || saveStatus.state === "saving" || busy}
              onClick={advance}
              title="收尾一步做完，前一步成了才做下一步：格式化并写盘 → 页标签改为「初校」→ 添加新页（清单最大页 +1）。新页页首要接着本页末字头的余文，加页时读的是盘上的本页，所以没写上就停下：不改标签、不加页"
            >
              <CheckCheck data-icon="inline-start" />
              格式化并初校
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={text === undefined}
              onClick={comment}
              title="把光标到行尾的内容改成注释（不印出、不占格）；有选区时从选区起点注到首行行尾，选区里后面每一行行首都加注释符 //："
            >
              <MessageSquareText data-icon="inline-start" />
              注释
            </Button>
            {headingInsertable(text) ? (
              <Button
                size="sm"
                variant="outline"
                onClick={insertHeading}
                title="在页首第一个字头前插入部题行 #**X部$（独占一列）。X 取该字头——部的第一个字头就是部首本身"
              >
                <Heading data-icon="inline-start" />
                插入标题行
              </Button>
            ) : null}
            <Button size="sm" variant="outline" disabled={!dirty || saveStatus.state === "saving"} onClick={onReset}
              title="丢弃还没写到磁盘的改动，回到已保存的内容">
              重置
            </Button>
            {/* vim 模式开关靠右，与上面的文本操作分开 */}
            <Button
              size="sm"
              variant={vimMode.enabled ? "secondary" : "outline"}
              aria-pressed={vimMode.enabled}
              className="ml-auto"
              onClick={() => vimMode.update(!vimMode.enabled)}
              title="vim 模式（默认关）：normal/insert 双模态，i/a/A/o/O/c/C 进入 insert，Esc 返回 normal；insert 模态保留 emacs/Alt 快捷键"
            >
              <SquareTerminal data-icon="inline-start" />
              Vim 模式
            </Button>
          </div>
          {/* 页首续文：本页开头缺上一页末字头的续文时提示；补入走编辑器事务（自动保存、记入历史） */}
          <HeadContinuationBar
            page={page}
            text={text}
            loaded={originalLoaded}
            onInsert={(from, insert) => {
              const editor = editorRef.current;
              if (!editor) return false;
              editor.insertText(from, insert, "input.head-continuation");
              return true;
            }}
          />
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
                vimMode={vimMode.enabled}
                hints={inlineHints}
                onDismissHint={dismissInlineHint}
              />
            ) : (
              <div className="text-muted-foreground flex h-full items-center justify-center text-sm">
                正在加载 {stem(page ?? 0)}.gj…
              </div>
            )}
          </div>
        </div>
      </ResizablePanel>
      </ResizablePanelGroup>
    </>
  );
}
