// 圈内数字 = 它所标字头的余画数（部首外笔画，useCrawlStrokes 的 extra_strokes）。书在每个余画组的第一个字头上
// 标该组余画：0 画、1 画的组不标，没有字的组跳过，「增」另成一圈。所以模板读不出的圈，可以由字头的余画补出来。
// 读不出的圈先要分清是「增」还是数字：
//  - 叠圈只有「数字」「数字＋增」两种：上圈是数字，其余是增；
//  - 页内的单圈：余画跟当前组一样是增（增补的字挂在组尾），变了才是数字；
//  - 页首的圈不知道上一组的余画：看圈里的字更像「增」还是更像那个数字（后端给出的各标签相似度）。
// 模板读出的数字与余画对不上时两者必有一错，标签留空交给读者。纯函数：给出一份改过标签的 scan。
import type { IRDocument } from "@/ir/types";
import type { L3Page } from "@/ir/layout3";
import type { HeadwordStrokes } from "./crawl-entries";
import { resolveRings, type RingHint } from "./circled-labels";
import type { ScanGrid, ScanRing } from "./scan-grid";

const DIGITS = "零一二三四五六七八九";

/** 圈注标签是不是数字（汉字数，一…九十九） */
export const isNumeral = (label: unknown): label is string =>
  typeof label === "string" && /^[一二三四五六七八九十]+$/.test(label);

/** 汉字数 → 数；不是数字为 null */
export function numeral(label: string): number | null {
  if (!isNumeral(label)) return null;
  if (!label.includes("十")) return label.length === 1 ? DIGITS.indexOf(label) : null;
  const parts = label.split("十");
  if (parts.length !== 2 || parts[0].length > 1 || parts[1].length > 1) return null;
  return (parts[0] ? DIGITS.indexOf(parts[0]) : 1) * 10 + (parts[1] ? DIGITS.indexOf(parts[1]) : 0);
}

/** 数 → 圈注里的写法：2 二、10 十、15 十五、20 二十、24 二十四 */
export function strokesLabel(extra: number): string {
  const tens = Math.floor(extra / 10), ones = extra % 10;
  return extra < 10 ? DIGITS[extra] : (tens > 1 ? DIGITS[tens] : "") + "十" + (ones ? DIGITS[ones] : "");
}

/** 页首的圈，更像「增」还是更像那个数字：胜出一方的相似度下限，不到就留给读者 */
const ALIKE_FLOOR = .4;
/** 页首的圈，那个数字还没有模板可比：「增」的相似度不到这个数就不像增，归数字 */
const ZENG_UNLIKE = .45;

export function fuseRingStrokes(doc: IRDocument, page: L3Page, scan: ScanGrid, text: string,
  strokes: Readonly<Record<string, HeadwordStrokes | null>>): ScanGrid {
  const rings = scan.rings ?? [];
  if (!rings.some((ring) => ring.label === null || isNumeral(ring.label))) return scan;
  const changes = new Map<ScanRing, ScanRing>();
  const infer = (hint: RingHint, label: string, by: "strokes" | "stack" = "strokes") =>
    changes.set(hint.ring, { ...hint.ring, label, by });
  let group: number | null = null;                       // 当前余画组的余画；页首第一个数字圈之前不知道
  const hints = resolveRings(doc, page, scan, text);
  for (let k = 0; k < hints.length;) {
    let end = k + 1;                                     // 一叠圈：自上而下相邻的几个
    while (end < hints.length && hints[end].stack === hints[end - 1].stack + 1) end++;
    const pile = hints.slice(k, end);
    k = end;
    if (pile[0].head === null || pile.some((hint) => hint.open)) continue;   // 页尾圈（字头在下一页）与正在填写的圈不管
    const extra = strokes[pile[0].head]?.extra_strokes ?? null;
    const typed = pile.find((hint) => isNumeral(hint.typed));
    const read = pile.find((hint) => !hint.done && isNumeral(hint.ring.label));
    if (typed || read) {
      // 这叠圈的数字已经有了：已录的以转写为准；模板读出的与余画核对，对不上就留给读者
      if (typed) group = extra ?? numeral(typed.typed!);
      else {
        const number = numeral(read!.ring.label as string);
        if (extra !== null && number !== extra)
          changes.set(read!.ring, { ...read!.ring, label: null, conflict: { label: read!.ring.label as string, extra } });
        group = extra ?? number;
      }
      for (const hint of pile) if (!hint.done && hint.stack > 0 && hint.ring.label === null) infer(hint, "增", "stack");
      continue;
    }
    const unread = pile.filter((hint) => !hint.done && hint.ring.label === null);
    if (!unread.length) continue;
    if (pile.length > 1) {
      // 叠圈只有「数字」「数字＋增」两种：上圈读不出就是数字（上圈若读作了增，下面那个不猜），其余是增
      if (unread[0].stack === 0 && extra !== null && extra >= 2) { infer(unread[0], strokesLabel(extra)); group = extra; }
      for (const hint of unread.slice(1)) infer(hint, "增", "stack");
      continue;
    }
    const [hint] = unread;
    if (extra === null) continue;                        // 站方未收的字：余画不知道，留给读者
    if (extra < 2 || extra === group) { infer(hint, "增"); continue; }   // 0、1 画不标数字；余画没变是增补的字
    if (group !== null) { infer(hint, strokesLabel(extra)); group = extra; continue; }
    // 页首：不知道上一组的余画，看圈里的字更像「增」还是更像那个数字
    const scores = hint.ring.scores;
    if (!scores) continue;
    const mine = scores[strokesLabel(extra)], zeng = scores["增"] ?? -1;
    if (mine === undefined) {
      if (zeng < ZENG_UNLIKE) { infer(hint, strokesLabel(extra)); group = extra; }
    } else if (Math.max(mine, zeng) >= ALIKE_FLOOR) {
      if (mine > zeng) { infer(hint, strokesLabel(extra)); group = extra; }
      else infer(hint, "增");
    }
  }
  return changes.size ? { ...scan, rings: rings.map((ring) => changes.get(ring) ?? ring) } : scan;
}
