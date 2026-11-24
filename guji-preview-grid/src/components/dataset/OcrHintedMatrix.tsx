// 渲染图 + 可疑额外内容提示。取本页两路已缓存的 OCR 文本，在浏览器内与当前编辑缓冲对齐，
// 把「转写有、OCR 没有」的成段文字换算成字格色块交给矩阵。只提示，不改文字。
import { useMemo, type ComponentProps } from "react";
import { MatrixPages, type CellMark } from "@/components/matrix/MatrixPages";
import { useOcrExtraHint } from "@/hooks/use-ocr-extra-hint";
import type { IRDocument } from "@/ir/types";
import type { PageEntry } from "./DatasetView";
import { ocrExtraMarks } from "./ocr-support";
import { useOcrText } from "./use-ocr-text";

type Props = Omit<ComponentProps<typeof MatrixPages>, "marks"> & { entry?: PageEntry; doc: IRDocument };

export function OcrHintedMatrix({ entry, doc, pages, ...rest }: Props) {
  const enabled = useOcrExtraHint();
  const ocr = useOcrText(entry, enabled);
  const page = pages[0];
  const marks = useMemo<CellMark[]>(
    () => (enabled && ocr && page ? ocrExtraMarks(doc, page, ocr) : []),
    [enabled, ocr, doc, page],
  );
  return <MatrixPages {...rest} pages={pages} marks={page && marks.length ? new Map([[page, marks]]) : undefined} />;
}
