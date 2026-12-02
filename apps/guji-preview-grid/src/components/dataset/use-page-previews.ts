// 校对区的预览层：原图与转写对齐出来的提示（未录的圈注、缺的 *、页尾待核），右键删除过的提示，以及渲染图排的
// 「把预览都补上之后」的页面。
//
// 渲染图排的不是当前文本，而是「把未录的圈注、缺的 * 都补上之后」的页面：圈注各占一个大字格、* 各占一个小字格，
// 后面的字顺次下移，与补上之后的版面一致，确认时版面不再跳动（ring-previews.ts）。假文本只给渲染图用：
// 光标定位、页尾候选字、空格对照都在它上面算，再换算回真实偏移；编辑器与原图侧的提示用的仍是真实偏移。
// 没有要补的就排当前文本本身。分两层：先补圈注（first），缺 * 的对齐在它上面做，再补 *（shown）。
//
// 「格式化」前把预览逐个确认掉（confirmPreviews）时每补一个按新文本重算：重算与这里渲染用的是同一套函数
// （ringHintsOn / starHintsOn），保证与逐个左键的结果相同。
import { useCallback, useEffect, useMemo, useState } from "react";
import type { InlineHint } from "@/components/editor/inline-hints";
import { applyBookLayout } from "@/ir/document-layout";
import { gj2ir } from "@/ir/gj2ir";
import { layout3, type L3Page } from "@/ir/layout3";
import type { IRDocument } from "@/ir/types";
import type { DatasetConfig } from "@/datasets/config";
import { resolveRings, type HeadStrokes, type RingHint } from "./circled-labels";
import { useCrawlStrokes } from "./crawl-entries";
import { cellKey, findMissingStars, hintTitle, type MissingStarHint } from "./missing-stars";
import { acceptPreviews, type ConfirmedPreviews } from "./preview-confirm";
import { liftRings, ringInlineHint, ringKey, ringPreview, ringShown, starCells, starPreview, through } from "./ring-previews";
import { ringHintsFor, ringStrokeHeads } from "./ring-strokes";
import { compareBlankCells, type ScanGrid } from "./scan-grid";
import { findTailHints, tailKey, type TailHint } from "./tail-hint";

/** 一份文本按书籍版式排出来的文档与各页（没有配置时不排） */
export interface PageLayout { doc: IRDocument; pages: L3Page[] }

export function layoutText(text: string, config: DatasetConfig | null): PageLayout {
  const parsed = gj2ir(text);
  if (!config) return { doc: parsed, pages: [] };
  const doc = applyBookLayout(parsed, config.layout);
  return { doc, pages: layout3(doc) };
}

/** 排出来的第一页正是本页时才能与原图对照 */
export const pageOn = (pages: readonly L3Page[], page: number | undefined): L3Page | undefined =>
  pages[0]?.no === page ? pages[0] : undefined;

type Cells = ReadonlySet<string>;
const NO_CELLS: Cells = new Set();

/** 去掉右键删除过的提示（已录的圈注照留：它不是提示，只是对照） */
const keepRings = (hints: RingHint[], dismissed: Cells) =>
  dismissed.size ? hints.filter((hint) => hint.done || !dismissed.has(ringKey(hint.ring))) : hints;
const keepStars = (hints: MissingStarHint[], dismissed: Cells) =>
  dismissed.size ? hints.filter((hint) => !dismissed.has(cellKey(hint.scan))) : hints;

/** 一份文本上的圈注提示：原图圈注 → 转写里对应的圈注（整页阅读序对齐） */
function ringHintsOn(layout: PageLayout, page: number | undefined, grid: ScanGrid | undefined, text: string, strokes: HeadStrokes | null): RingHint[] {
  const current = pageOn(layout.pages, page);
  if (!grid?.rings?.length || !current) return [];
  return ringHintsFor(layout.doc, current, grid, text, strokes);
}

/** 一份文本上的缺 * 提示：原图空格 → 转写缺 * 的位置（阅读序对齐）；偏移是这份文本的 */
function starHintsOn(layout: PageLayout, page: number | undefined, grid: ScanGrid | undefined, text: string): MissingStarHint[] {
  const current = pageOn(layout.pages, page);
  return grid && current ? findMissingStars(layout.doc, current, grid, text) : [];
}

/** 字头余画查询失败后的重试间隔（毫秒）；用完仍失败，落点拿不准的数字圈就一直不给数字 */
const RING_RETRIES = [1000, 3000, 9000];

/** 圈内数字 = 所标字头的余画：读不出的标签按它补，读出的与它核对，落点拿不准的在候选字头里按它选。
 *  每个待补的圈可能标的字头（落点拿不准时候选都算）一次子进程查完；没查到（查询未返回或失败）为 null。
 *  按本页页号查：同一字头在书里几处收录时余画随页而异 */
function useRingStrokes(base: readonly RingHint[], page: number | undefined): HeadStrokes | null {
  const headsKey = useMemo(() => [...ringStrokeHeads(base)].join(""), [base]);
  const heads = useMemo(() => new Set([...headsKey]), [headsKey]);
  const { result, retry } = useCrawlStrokes(heads, page);
  const failed = result.status === "error";
  // 查询失败按间隔自动重试。重试的次数跟着要查的字头清单一起存：清单换了，计数自然从头来
  const [retried, setRetried] = useState({ key: "", count: 0 });
  const retries = retried.key === headsKey ? retried.count : 0;
  useEffect(() => {
    if (!failed || retries >= RING_RETRIES.length) return;
    const timer = setTimeout(() => {
      setRetried((prev) => ({ key: headsKey, count: (prev.key === headsKey ? prev.count : 0) + 1 }));
      retry();
    }, RING_RETRIES[retries]);
    return () => clearTimeout(timer);
  }, [failed, retries, retry, headsKey]);
  return result.status === "ready" ? result.data?.strokes ?? null : null;
}

export function usePagePreviews({ page, text, config, layout, grid }: {
  page: number | undefined;
  text: string | undefined;
  config: DatasetConfig | null;
  /** 当前文本排出来的版面 */
  layout: PageLayout;
  grid: ScanGrid | undefined;
}) {
  const source = text ?? "";

  // 右键删除的提示，按原图格记：同一原图格在继续编辑后不再出现，换页即清
  const [dismissed, setDismissed] = useState<{ page: number | undefined; cells: Cells }>({ page: undefined, cells: NO_CELLS });
  const dismissedCells = dismissed.page === page ? dismissed.cells : NO_CELLS;
  const dismiss = useCallback((cell: string) => {
    setDismissed((prev) => ({ page, cells: new Set(prev.page === page ? prev.cells : []).add(cell) }));
  }, [page]);

  // ---- 圈注：未录的左键补 #(标签)，只改编辑缓冲 ----
  const ringBase = useMemo(() => {
    const current = pageOn(layout.pages, page);
    return grid?.rings?.length && current ? resolveRings(layout.doc, current, grid, source) : [];
  }, [layout, page, grid, source]);
  const strokes = useRingStrokes(ringBase, page);
  // 余画还没查到：落点拿不准的数字圈先不给数字
  const ringHints = useMemo(() => ringHintsOn(layout, page, grid, source, strokes), [layout, page, grid, source, strokes]);
  const rings = useMemo(() => keepRings(ringHints, dismissedCells), [ringHints, dismissedCells]);

  // ---- 第一层：补上圈注 ----
  const first = useMemo(() => {
    const preview = ringPreview(source, rings);
    if (!preview || !config) return { rings: preview, ...layout, text: source };
    return { rings: preview, ...layoutText(preview.text, config), text: preview.text };
  }, [source, rings, config, layout]);

  // ---- 缺 *：对齐在补了圈注的那层文本上做，落点记两套：真实文本的（编辑器、原图侧、点击都用它）和那层文本的（补进渲染图用） ----
  const found = useMemo(() => starHintsOn(first, page, grid, first.text), [first, page, grid]);
  const stars = useMemo(() => {
    const kept = keepStars(found, dismissedCells);
    const real = first.rings ? (pos: number) => first.rings!.back(pos) : (pos: number) => pos;
    return {
      hints: kept.map((hint) => ({ ...hint, insertAt: real(hint.insertAt), rangeEnd: real(hint.rangeEnd) })),
      preview: starPreview(first.text, kept),
    };
  }, [found, dismissedCells, first]);

  // ---- 第二层（渲染图排的页面）：再补上 *。rings 是圈注预览在最外层文本里的位置 ----
  const shown = useMemo(() => {
    const second = stars.preview;
    if (!second || !config) return { ...first, stars: null, map: through(first.rings, null) };
    return {
      ...layoutText(second.text, config),
      text: second.text,
      rings: first.rings ? liftRings(first.rings, second) : null,
      stars: second,
      map: through(first.rings, second),
    };
  }, [first, stars.preview, config]);
  const shownPage = shown.pages[0];
  const scanPage = pageOn(shown.pages, page);

  // 空格对照：原图有墨、渲染为空的红格（空格高亮常开、与格线无关）
  const blankCells = useMemo(
    () => (grid && scanPage ? new Map([[scanPage, compareBlankCells(scanPage, grid)]]) : undefined),
    [grid, scanPage],
  );

  // 页尾待核：页尾（最左大列的底部）留着原图有墨、渲染为空的红格时，把库文邻文的字逐个预先画在这些红格上；
  // 左键第 k 格补上前 k 字（注释行保持在最后），右键删除那一格的提示。红格取自渲染图排的那一页；「注释行之后
  // 已补几字」只认真补进去的，所以文本用没补 * 的那一层，替换范围再换算回真实文本。一行注释、一列红格，每次渲染现算
  const tailFound = scanPage ? findTailHints(scanPage, blankCells?.get(scanPage), first.text) : [];
  const tailHints: TailHint[] = tailFound
    .map((hint) => first.rings ? { ...hint, replaceFrom: first.rings.back(hint.replaceFrom), replaceTo: first.rings.back(hint.replaceTo) } : hint)
    .filter((hint) => !dismissedCells.has(tailKey(hint.cell)));

  // 预览的圈注与 * 在渲染图上的格，以及只为排版补进去、不画环的那些带圈大字
  const marks = useMemo(() => ({
    rings: shown.rings && shownPage ? ringShown(shown.rings, shownPage, shown.doc) : null,
    stars: shown.stars && shownPage ? starCells(shown.stars, shownPage, shown.doc) : [],
  }), [shown, shownPage]);

  // 编辑器里的预览：缺 * 的位置画 *，未录的圈注在插入位置画 #(标签)。缺 * 在前：同一位置只能画一个标记时它优先
  const inlineHints = useMemo((): InlineHint[] => [
    ...stars.hints.map((hint) => ({
      id: cellKey(hint.scan), pos: hint.insertAt, title: hintTitle(hint), insert: "*".repeat(hint.count), uncertain: !hint.certain,
    })),
    ...rings.flatMap((hint) => { const inline = ringInlineHint(hint); return inline ? [inline] : []; }),
  ], [stars.hints, rings]);

  /** 「格式化」前把页上的预览逐个确认掉——先圈注、后缺的 *——与逐个左键的结果相同（每补一个按新文本重算，
   *  见 acceptPreviews）；右键删除过的预览不补。没有要补的返回 undefined。每次点击现算 */
  const confirmPreviews = (): ConfirmedPreviews | undefined => {
    // 没有原图网格就没有提示
    if (text === undefined || !grid) return undefined;
    const ringsOf = (s: string) => keepRings(ringHintsOn(layoutText(s, config), page, grid, s, strokes), dismissedCells);
    const starsOf = (s: string) => keepStars(starHintsOn(layoutText(s, config), page, grid, s), dismissedCells);
    const confirmed = acceptPreviews(text, rings, ringsOf, starsOf);
    return confirmed.rings.count || confirmed.stars.count ? confirmed : undefined;
  };

  return {
    /** 圈注提示（已去掉右键删除的） */
    rings,
    /** 缺 * 提示，偏移是真实文本的 */
    starHints: stars.hints,
    /** 页尾候选字：每处页尾红格一个，左键补上邻文的前 k 字 */
    tailHints,
    inlineHints,
    /** 渲染图排的那一层：文本、排版，以及与真实文本的偏移换算（map） */
    shown,
    /** 渲染图排出的第一页；scanPage 是它正好是本页时（才能与原图对照） */
    shownPage,
    scanPage,
    blankCells,
    marks,
    /** 书脑余画按它算：页上有待确定的圈注预览时是补上预览之后的文本，否则就是当前文本 */
    registerText: first.rings ? first.text : text,
    confirmPreviews,
    dismiss,
  };
}
