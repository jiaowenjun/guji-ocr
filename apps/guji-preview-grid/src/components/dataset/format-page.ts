// 「格式化」按钮背后的一串写盘：补预览 → 格式化 → 截去页尾溢出，几步各写各的盘、逐处记入草稿变动历史。
// 与 React 无关：自动保存实例、本页文本与版式由调用方给。
import { toast } from "sonner";
import type { BookLayout } from "@/ir/layout-config";
import type { Autosave } from "./autosave";
import { formatDocument } from "./format-document";
import { overflowNote, truncateOverflow } from "./format-overflow";
import { stem } from "./page-entry";
import { previewConfirmChanges, previewConfirmNotes, type ConfirmedPreviews } from "./preview-confirm";

export interface FormatRequest {
  autosave: Autosave;
  page: number;
  /** 编辑缓冲里的本页文本 */
  text: string;
  layout: BookLayout | undefined;
  /** 页上还有预览（未录的圈注、缺的 *）时由校对区算好：都补上之后的文本与逐处改动 */
  confirmed?: ConfirmedPreviews;
  /** 编辑器里改缓冲的次数：一步写盘前后不一样，说明用户在写盘期间又打了字 */
  typedCount: () => number;
}

/** 格式化（一键）：<U+xxxx>编号转写为实际字符、全角及行首半角空格逐个→*、行内半角空格串→*、正文后尾空白清除、
 *  紧挨在不占格标点前的 * 挪到标点之后（开书名号前／后的 * 落在开书名号前，format-stars.ts）、
 *  ◎→〇、•・→·、半角 ,→，、〔书名〕→【书名】、全角括号/速记归一、#(X 补右括号、同行重复 # 合并、行首逗号回贴前行大字、自动流式＋均式折行，
 *  保留大小字边界与显式 $ 换列。
 *  格式化即保存（2026-11-15）：不等防抖立刻写盘，缓冲与磁盘同形；没写上时改动留在缓冲里等重试。
 *  页上还有预览时先把它们都补上：这是单独的一次写盘，逐处记入草稿变动历史；格式化在补上之后的文本上做，另一次写盘。
 *  格式化之后正文排到第 9 大列及以后的部分不在这一页上，截去（format-overflow.ts）：又是单独的一步，历史里记
 *  input.format-truncate。已是标准写法、只是页尾溢出的，截断照做。
 *
 *  几步各写各的盘，后一步等前一步写完再排：后面的改动位置以前一步写盘的文本为准，并作同一次保存的话服务端核对
 *  不上，历史里就只剩整篇改写。写盘失败不拦后面的步骤（都留在缓冲里等自动重试）；写盘期间用户又打了字才停：
 *  手里的全文已经过时，不能盖掉新打的字，剩下的留给下一次点击。
 *  返回写盘是否成功（缓冲已全部写盘）；停在半路的返回 false */
export async function formatPage({ autosave, page, text, layout, confirmed, typedCount }: FormatRequest): Promise<boolean> {
  /** 写一步并等它写完；写盘期间用户又打了字返回 null（后面的步骤不做） */
  const saveStep = async (): Promise<boolean | null> => {
    const typed = typedCount();
    const ok = await autosave.flush(page);
    return ok && typedCount() !== typed ? null : ok;
  };

  if (confirmed) {
    autosave.edit(page, confirmed.stars.text, previewConfirmChanges(confirmed));
    if ((await saveStep()) === null) return false;
  }
  const source = confirmed?.stars.text ?? text;
  const { text: formatted, spaces, stars, circles, dots, brackets, commas, codepoints } = formatDocument(source, layout);
  const cut = truncateOverflow(formatted, layout);
  const reformatted = formatted !== source;
  if (!reformatted && !cut && !confirmed) {
    toast.success(`@${page} 已是标准写法，无需格式化`);
    // 已是标准写法：缓冲里可能还留着没写盘的改动，照样送出
    return autosave.flush(page);
  }
  let saved: Promise<boolean> = Promise.resolve(true);
  if (reformatted) {
    autosave.edit(page, formatted, [], "format");
    if (cut) {
      // 截断的改动位置以格式化之后写盘的文本为准：先等全文写完
      if ((await saveStep()) === null) return false;
    } else {
      saved = autosave.flush(page);
    }
  }
  if (cut) {
    autosave.edit(page, cut.text, [cut.change]);
    saved = autosave.flush(page);
  }
  const detail = [
    ...(confirmed ? previewConfirmNotes(confirmed) : []),
    codepoints > 0 ? `<U+xxxx>→字符 ${codepoints} 处` : "",
    spaces > 0 ? `占位空格→* ${spaces} 处` : "",
    stars > 0 ? `* 归位 ${stars} 处` : "",
    circles > 0 ? `◎→〇 ${circles} 处` : "",
    dots > 0 ? `•・→· ${dots} 处` : "",
    brackets > 0 ? `〔〕→【】 ${brackets} 处` : "",
    commas > 0 ? `,→， ${commas} 处` : "",
    // 只补了预览或只截了页尾、别的本来就是标准写法
    reformatted ? "流式＋均式排版、括号归一、字头独占一行" : "",
    cut ? overflowNote(cut) : "",
  ]
    .filter(Boolean)
    .join("；");
  if (await saved) toast.success(`@${page} 已格式化（${detail}）并保存 ${stem(page)}.gj`);
  return saved;
}
