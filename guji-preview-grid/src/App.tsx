// 应用外壳：单行工具栏（校对视图工具栏经 portal 注入壳层插槽，见 use-toolbar-slot）+ 校对视图。
// 校对 = 数据集对照工作流（扫描原图 | 刻本渲染 | .gj 编辑器 三列），打开即此视图。
// 原「编辑」双栏模式已移除；OCR 预取、流程演示两个调试视图及其切换按钮亦已移除；
// 通用编辑/预览见姊妹项目 guji-preview
import { Toaster } from "sonner";
import { DatasetView } from "@/components/dataset/DatasetView";
import { useTheme } from "@/hooks/use-theme";
import { TOOLBAR_SLOT_ID } from "@/hooks/use-toolbar-slot";
import { FrameReview } from "@/components/frame-review/FrameReview";

export default function App() {
  const { resolved } = useTheme();

  if (window.location.pathname === "/frame-review") return (
    <>
      <FrameReview />
      <Toaster
        theme={resolved}
        position="bottom-right"
        richColors
        closeButton
        duration={6000}
        containerAriaLabel="通知"
        toastOptions={{ closeButtonAriaLabel: "关闭通知" }}
      />
    </>
  );

  return (
    <>
      <div className="bg-background text-foreground flex h-svh flex-col">
        <header className="flex flex-wrap items-center gap-2 border-b px-3 py-1.5">
          {/* 工具栏插槽：校对视图的工具栏经 portal 注入（见 use-toolbar-slot） */}
          <div
            id={TOOLBAR_SLOT_ID}
            className="flex min-w-0 flex-1 flex-wrap items-center gap-2"
          />
          <a href="/frame-review" target="_blank" rel="noreferrer" className="text-muted-foreground text-xs hover:underline">内容框复核</a>
        </header>

        <DatasetView editorTheme={resolved} />
      </div>
      <Toaster
        theme={resolved}
        position="bottom-right"
        richColors
        closeButton
        duration={6000}
        containerAriaLabel="通知"
        toastOptions={{ closeButtonAriaLabel: "关闭通知" }}
      />
    </>
  );
}
