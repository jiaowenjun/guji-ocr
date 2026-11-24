// 应用外壳：单行工具栏（左侧插槽=当前视图工具栏 portal 注入，右侧=Vim 模式开关）+ 当前视图。
// 校对 = 数据集对照工作流（扫描原图 | 刻本渲染 | .gj 编辑器 三列），打开即此视图。
// 原「编辑」双栏模式已移除；OCR 预取、流程演示两个调试视图及其切换按钮亦已移除；
// 通用编辑/预览见姊妹项目 guji-preview
import { Toaster } from "sonner";
import { SquareTerminal } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { DatasetView } from "@/components/dataset/DatasetView";
import { useTheme } from "@/hooks/use-theme";
import { TOOLBAR_SLOT_ID } from "@/hooks/use-toolbar-slot";
import { useVimMode } from "@/hooks/use-vim-mode";

export default function App() {
  const { resolved } = useTheme();
  const vimMode = useVimMode();

  return (
    <TooltipProvider>
      <div className="bg-background text-foreground flex h-svh flex-col">
        <header className="flex flex-wrap items-center gap-2 border-b px-3 py-1.5">
          {/* 左侧插槽：当前视图经 portal 注入各自工具栏（见 use-toolbar-slot） */}
          <div
            id={TOOLBAR_SLOT_ID}
            className="flex min-w-0 flex-1 flex-wrap items-center gap-2"
          />
          <div className="flex items-center gap-2">
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  size="icon-sm"
                  variant={vimMode.enabled ? "default" : "ghost"}
                  aria-label="Vim 模式"
                  aria-pressed={vimMode.enabled}
                  onClick={() => vimMode.update(!vimMode.enabled)}
                >
                  <SquareTerminal />
                </Button>
              </TooltipTrigger>
              <TooltipContent>
                vim 模式（默认关）：normal/insert 双模态，i/a/A/o/O/c/C 进入
                insert，Esc 返回 normal；insert 模态保留 emacs/Alt 快捷键
              </TooltipContent>
            </Tooltip>

          </div>
        </header>

        <DatasetView editorTheme={resolved} vimMode={vimMode.enabled} />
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
    </TooltipProvider>
  );
}
