// 数据集对照视图（校对页）：扫描原图 | 刻本渲染 | .gj 编辑器 三列对照。
// 清单经本地 API 读取 manifest；scripts/link-dataset.sh 只准备资源符号链接。
// 改动自动保存：datasetSave dev 中间件（scripts/dataset-save-plugin.ts）写回
// datasets/kangxi-gold/annotations/NNNN.gj，逐处改动记入 datasets/kangxi-gold/edit-history/NNNN.jsonl。
// 本组件只做接线：数据（use-dataset-data）、当前页（use-page-nav）、自动保存（use-page-autosave）、
// 改清单的动作（use-dataset-actions）、格式化（format-page）、顶栏（DatasetToolbar）、三栏（DatasetWorkspace）。
import { useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { Database } from "lucide-react";
import { useToolbarSlot } from "@/hooks/use-toolbar-slot";
import { DatasetToolbar } from "./DatasetToolbar";
import { DatasetWorkspace } from "./DatasetWorkspace";
import { formatPage } from "./format-page";
import { resolvePageContinuation } from "./headwords";
import type { ConfirmedPreviews } from "./preview-confirm";
import { useDatasetActions } from "./use-dataset-actions";
import { useDatasetIndex, useDatasetText } from "./use-dataset-data";
import { useDatasetOutline } from "./use-dataset-outline";
import { usePageAutosave } from "./use-page-autosave";
import { useJumpShortcut, usePageNav } from "./use-page-nav";

export type { PageEntry } from "./page-entry";

export function DatasetView({
  editorTheme = "light",
}: {
  editorTheme?: "light" | "dark";
}) {
  const { index, config, error, reload, apply } = useDatasetIndex();
  const { texts, ensure, put } = useDatasetText();
  // 停在哪页按数据集 id 记住，下次打开回到这里
  const { idx, entry, goTo, step, jumpTo, recent } = usePageNav(index, config?.id);
  const [jumpOpen, setJumpOpen] = useState(false);
  const openJump = useCallback(() => setJumpOpen(true), []);
  useJumpShortcut(openJump);
  const page = entry?.page;
  const original = page !== undefined ? texts[page] : undefined;
  const { autosave, edits, text, dirty, saveStatus, onChange, onDocChange, reset, typedCount } =
    usePageAutosave(page, original, put);
  const actions = useDatasetActions({ index, texts, apply, reload, jumpTo });
  const [cells, setCells] = useState(false); // 字格开关：渲染图与原图的格线同开同关（默认关）；空格高亮常开
  const outline = useDatasetOutline(index); // 卷部大纲：后台取，给跳页面板和缩略图用
  const toolbarSlot = useToolbarSlot(); // 工具栏注入壳层插槽（见 JSX 内 portal）

  // 当前页 + 相邻页预取
  useEffect(() => {
    if (!index) return;
    ensure([index[idx]?.page, index[idx - 1]?.page, index[idx + 1]?.page].filter(
      (p): p is number => p !== undefined,
    ));
  }, [index, idx, ensure]);

  // 页首跨页归属：当前页用编辑缓冲实时判定；回溯读已取文本（含各页未保存编辑）
  const indexPages = useMemo(() => (index ? index.map((p) => p.page) : []), [index]);
  const knownTexts = useMemo(() => ({ ...texts, ...edits }), [texts, edits]);
  const continuation = useMemo(
    () => (page !== undefined ? resolvePageContinuation(text, page, indexPages, knownTexts) : null),
    [text, page, indexPages, knownTexts],
  );
  // 宿主候选页缺文本：补取后重算（挂起而非跳过，防选错宿主）
  useEffect(() => {
    if (continuation?.state === "pending") ensure(continuation.needPages);
  }, [continuation, ensure]);

  /** 格式化并写盘（见 format-page.ts）；confirmed 是校对区算好的「页上预览都补上」 */
  const format = async (confirmed?: ConfirmedPreviews): Promise<boolean> => {
    if (page === undefined || text === undefined) return false;
    return formatPage({ autosave, page, text, layout: config?.layout, confirmed, typedCount });
  };
  /** 「格式化并初校」：格式化并写盘 → 本页标签改为初校 → 添加新页，前一步成了才做下一步 */
  const formatAndAdvance = (confirmed?: ConfirmedPreviews) => actions.advance(page, () => format(confirmed));

  if (error || !index) {
    return (
      <div className="text-muted-foreground flex flex-1 flex-col items-center justify-center gap-2 p-8 text-sm">
        <Database className="size-10 opacity-30" />
        <p>{error ? "数据集访问层读取失败" : "正在读取数据集清单…"}</p>
        {error ? <p className="text-xs">{error}；请确认本地开发服务可用后刷新页面</p> : null}
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* 工具栏经 portal 注入 App 壳层单行工具栏左侧插槽，与其合并为一行 */}
      {toolbarSlot &&
        createPortal(
          <DatasetToolbar
            index={index}
            idx={idx}
            recent={recent}
            outline={outline}
            jumpOpen={jumpOpen}
            onJumpOpenChange={setJumpOpen}
            onGo={goTo}
            onStep={step}
            busy={actions.busy}
            nextPage={actions.nextPage}
            onAdd={() => void actions.addPage(actions.nextPage)}
            onSetStatus={(status) => {
              if (page !== undefined) void actions.setStatus(page, status);
            }}
            cells={cells}
            onToggleCells={() => setCells((v) => !v)}
            continuation={continuation}
          />,
          toolbarSlot,
        )}

      <DatasetWorkspace
        entry={entry}
        config={config}
        text={text}
        originalLoaded={original !== undefined}
        dirty={dirty}
        cells={cells}
        editorTheme={editorTheme}
        onChange={onChange}
        onDocChange={onDocChange}
        saveStatus={saveStatus}
        onReset={reset}
        onFormat={format}
        onAdvance={formatAndAdvance}
        busy={actions.busy}
        toolbarSlot={toolbarSlot}
      />
    </div>
  );
}
