// 编辑器栏的工具栏：作用于 .gj 源码的快捷操作（改动自动保存；重置丢弃没写到磁盘的改动）。只管按钮，动作由校对区传入。
import { CheckCheck, Heading, MessageSquareText, Wand2 } from "lucide-react";
import { Button } from "@/components/ui/button";

export function EditorToolbar({ loaded, canFormat, canReset, onFormat, onAdvance, onComment, onTitleMarks, onInsertHeading, onReset }: {
  /** 本页文本已取到 */
  loaded: boolean;
  /** 写盘在途、加页相关的步骤在跑时，格式化的两个入口都停用 */
  canFormat: boolean;
  canReset: boolean;
  onFormat: () => void;
  onAdvance: () => void;
  onComment: () => void;
  onTitleMarks: () => void;
  /** 只在真能插标题行时给（页首第一个字头是部首、前面还没有标题行），否则不显示按钮 */
  onInsertHeading?: () => void;
  onReset: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2 border-b px-2 py-1">
      <Button
        size="sm"
        variant="outline"
        disabled={!loaded || !canFormat}
        onClick={onFormat}
        title="先自动补上未录圈注的预览和缺的 *，再规范化为校对标准写法并自动保存：<U+xxxx>编号→实际字符；空格→*（行首半角空格逐个占格，行内半角连续空格合并为一个）；按语 ◎→〇；#（X）→#(X)；括号内 z→增、数字→汉字；#(X 补右括号；同行重复 # 合并、行首逗号回贴前行大字；按流式＋均式自动折行分列，保留 $ 强制换列；正文排到第 9 大列及以后的部分截去；快捷键 Ctrl-⌥-F"
      >
        <Wand2 data-icon="inline-start" />
        格式化
      </Button>
      <Button
        size="sm"
        variant="outline"
        disabled={!loaded || !canFormat}
        onClick={onAdvance}
        title="收尾一步做完，前一步成了才做下一步：格式化并写盘 → 页标签改为「初校」→ 添加新页（清单最大页 +1）。新页页首要接着本页末字头的余文，加页时读的是盘上的本页，所以没写上就停下：不改标签、不加页"
      >
        <CheckCheck data-icon="inline-start" />
        格式化并初校
      </Button>
      <Button
        size="sm"
        variant="outline"
        disabled={!loaded}
        onClick={onComment}
        title="把光标到行尾的内容改成注释（不印出、不占格）；有选区时从选区起点注到首行行尾，选区里后面每一行行首都加注释符 //："
      >
        <MessageSquareText data-icon="inline-start" />
        注释
      </Button>
      <Button
        size="sm"
        variant="outline"
        disabled={!loaded}
        onClick={onTitleMarks}
        title="书名号归一化：把本页成对的 《书名》 换成标准写法 【书名】（站点转录把书名写作《》，原书里是黑框）。整页一起换，注释里的不动；撤销一步还原。【】框里的、没有配对另一半的书名号不算成对，不动，提示里报数。「格式化」不做这一步"
      >
        《》→【】
      </Button>
      {onInsertHeading ? (
        <Button
          size="sm"
          variant="outline"
          onClick={onInsertHeading}
          title="在页首第一个字头前插入部题行 #**X部$（独占一列）。X 取该字头——部的第一个字头就是部首本身"
        >
          <Heading data-icon="inline-start" />
          插入标题行
        </Button>
      ) : null}
      <Button size="sm" variant="outline" disabled={!canReset} onClick={onReset}
        title="丢弃还没写到磁盘的改动，回到已保存的内容">
        重置
      </Button>
    </div>
  );
}
