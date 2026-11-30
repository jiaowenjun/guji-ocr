// 页首续文：本页开头是否缺上一页末字头的续文。判定在 kangxi_page_tool.py（head-continuation：
// 以前页 .gj 现状算出上一页末字头的站点全文余段，对照本页开头，并给原图证据）；这里只有
// 结果的形状、要不要提示、提示文案和补入位置。
import type { EditOp } from "@/components/editor/edit-ops";

export interface HeadContinuation {
  ok?: boolean;
  page?: number;
  /** none 前页末字头已收全；ok 本页开头就是余文的开头；partial 本页开头接在余文中间；
   *  missing 整段没排入；unknown 算不出余段（前页不在数据集、还没有内容、尾部与库文对不上） */
  state: "none" | "ok" | "partial" | "missing" | "unknown";
  /** 缺的这段字在原图上的证据（partial／missing 才有）：ocr 本页 OCR 开头读到了它；
   *  against 本页 OCR 开头是本页现有的文字（它不在本页页首）；none 无 OCR 或读不出 */
  evidence?: "ocr" | "against" | "none";
  /** 上一页末字头及其所在页（前页是纯延续页时更早） */
  host?: string;
  host_page?: number;
  /** 缺了几字（去标点后的正文字数）；rest_chars 是余文总字数 */
  offset?: number;
  rest_chars?: number;
  /** 缺的字的开头（展示用） */
  missing?: string;
  /** 补入原文：排在本页首行之前的整行（一段一行，同 add 草稿）与接在本页首行行首的半行 */
  insert_before?: string[];
  prepend?: string;
  /** unknown 的原因 */
  reason?: string | null;
}

/** 需要提示的结果：缺了字，且原图没有说「这段不在本页页首」 */
export function headNotice(result: HeadContinuation | undefined): HeadContinuation | null {
  if (!result || (result.state !== "partial" && result.state !== "missing")) return null;
  if (result.evidence === "against") return null;
  if (!(result.offset && result.offset > 0)) return null;
  return result;
}

export function headNoticeText(result: HeadContinuation): { title: string; detail: string } {
  const where = result.host_page !== undefined && result.host_page !== (result.page ?? 0) - 1
    ? `@${result.host_page}`
    : "上一页";
  const head = result.host ? `「${result.host}」` : "";
  const offset = result.offset ?? 0;
  const title = offset < (result.rest_chars ?? offset)
    ? `页首缺${where}${head}续文的前 ${offset} 字`
    : `页首缺${where}${head}的续文 ${offset} 字`;
  return {
    title,
    detail: result.evidence === "ocr" ? "本页原图开头读到了这段字" : "本页 OCR 没能确认，请对照原图",
  };
}

export interface HeadInsertion {
  /** 第一个内容行的行首（UTF-16 偏移） */
  from: number;
  insert: string;
  /** 这次补入在编辑器里的改动（测试与历史核对用） */
  op: EditOp;
}

/** 补入位置：@页码 行之后、第一个内容行（空行与注释行不算内容）的行首。
 *  没有以 @页码 行开头时不补——续文不能排到它前面 */
export function planHeadInsertion(doc: string, result: HeadContinuation): HeadInsertion | null {
  const lines = (result.insert_before ?? []).filter((line) => line.trim());
  const half = result.prepend ?? "";
  if (!lines.length && !half) return null;
  if (!/^@\d+\r?(\n|$)/.test(doc)) return null;
  let at = 0;
  let from = -1;
  for (const line of doc.split("\n")) {
    const s = line.trim();
    if (!/^@\d+$/.test(s) && s && !s.startsWith("//") && !/^=+$/.test(s)) {
      from = at;
      break;
    }
    at += line.length + 1;
  }
  if (from < 0) return null;
  const insert = (lines.length ? `${lines.join("\n\n")}\n\n` : "") + half;
  return { from, insert, op: { from, to: from, insert } };
}
