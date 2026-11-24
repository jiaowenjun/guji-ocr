import { Button } from "@/components/ui/button";
import { setOcrExtraHint, useOcrExtraHint } from "@/hooks/use-ocr-extra-hint";

/** 工具栏里的「多余提示」开关：只管显示与否，提示从不改文字。 */
export function OcrExtraHintToggle() {
  const enabled = useOcrExtraHint();
  return (
    <Button
      size="sm"
      variant={enabled ? "secondary" : "outline"}
      aria-pressed={enabled}
      onClick={() => setOcrExtraHint(!enabled)}
      title="转写里有、OCR 里没有的成段文字（8 字起，整页与分列 OCR 都没有）在渲染图里画深红斜纹，疑似草稿多出。OCR 整段漏识也会这样标：请对照原图，确认是多出的再手动删除"
    >
      多余提示{enabled ? "开" : "关"}
    </Button>
  );
}
