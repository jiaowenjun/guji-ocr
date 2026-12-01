// 书脑（鱼尾栏）下半格的信息：卷名、部首、余画、页码。原书只在偶数页印（半叶的 b 面），奇数页留白。
// 数据来自 kangxi_page_tool.py register-info（tools/dataset/register_info.py 的口径）；本页文本随请求
// 带上（编辑缓冲），圈注一改，余画立刻跟着变。页上还有待确定的圈注预览时，把「补上预览之后」的文本也带去：
// 余画先按它显示、标成待确定；预览确认进文本（或被删掉）后重查，样式跟着回到正常。
import { useEffect, useState } from "react";
import { callPageTool } from "@/lib/page-tool";

/** register-info 返回的本页信息（去掉推导过程的字段） */
export interface RegisterInfo {
  /** blank 没有正文；mulu 卷首总目页（只有卷名和页码）；text 正文页 */
  kind: "blank" | "mulu" | "text";
  juan: string | null;
  /** 部名，文本写法（如「𡯁部」）；总目页为 null */
  radical: string | null;
  /** 余画写法（如「十九畫至二十四畫」「一畫 二畫」）；部首自身所在的页没有 */
  strokes: string | null;
  /** 余画靠的是待确定的圈注：只按已确定的文本算会不一样 */
  strokesPending: boolean;
  /** 页码：卷内叶号（总目页是总目自己的叶号）；奇数页为 null */
  leaf: number | null;
  flags: string[];
}

/** 查之前等的时间（毫秒）。open：打开一页后——上一页最后的改动停止输入 0.4 秒才写盘，卷名、部首、
 *  余画组是从前面各页的盘上文本延续下来的，查早了读到旧的；edit：缓冲一变，隔这么久重查 */
export const registerInfoDelays = { open: 600, edit: 500 };

/** 本页书脑下半格。奇数页不查、返回 null（原书奇数页下半格不印）。 */
export function useRegisterInfo(page: number | undefined, text: string | undefined, preview: string | undefined, loaded: boolean): RegisterInfo | null {
  const [snap, setSnap] = useState<{ page: number; text: string; preview: string; result: RegisterInfo } | null>(null);
  // 换了页旧结果即作废；text、preview 是出这个结果时的两份文本，变了就重查
  const current = page !== undefined && snap?.page === page ? snap : null;

  useEffect(() => {
    if (page === undefined || page % 2 === 1 || !loaded || text === undefined || preview === undefined) return;
    if (current !== null && current.text === text && current.preview === preview) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      callPageTool<RegisterInfo>({ action: "register-info", page, text, ...(preview !== text ? { preview } : {}) }, controller.signal)
        .then((result) => {
          if (!controller.signal.aborted) setSnap({ page, text, preview, result });
        })
        .catch(() => {
          /* 查不到就不画；换页或再改动时会重查 */
        });
    }, current === null ? registerInfoDelays.open : registerInfoDelays.edit);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [page, loaded, text, preview, current]);

  return current?.result ?? null;
}

const DIGITS = "零一二三四五六七八九";

/** 页码的普通数字写法（与 register_info.py 的 cn 一致）：一…十、十一…十九、二十、二十一…、一百、一百零一。
 *  不用原书的廿、卅。 */
export function leafNumber(n: number): string {
  if (!Number.isInteger(n) || n < 0 || n >= 10000) throw new Error(`页码超出范围：${n}`);
  if (n < 10) return DIGITS[n];
  if (n === 10) return "十";
  if (n < 20) return "十" + DIGITS[n % 10];
  if (n < 100) return DIGITS[Math.floor(n / 10)] + "十" + (n % 10 ? DIGITS[n % 10] : "");
  if (n < 1000) {
    const head = DIGITS[Math.floor(n / 100)] + "百";
    const rest = n % 100;
    if (rest === 0) return head;
    if (rest < 10) return head + "零" + DIGITS[rest];
    if (rest < 20) return head + "一十" + (rest % 10 ? DIGITS[rest % 10] : "");
    return head + leafNumber(rest);
  }
  const head = DIGITS[Math.floor(n / 1000)] + "千";
  const rest = n % 1000;
  if (rest === 0) return head;
  if (rest < 10) return head + "零" + DIGITS[rest];
  if (rest < 100) return head + "零" + leafNumber(rest);
  return head + leafNumber(rest);
}
