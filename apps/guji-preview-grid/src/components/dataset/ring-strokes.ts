// 圈内数字 = 它所标字头的余画数（部首外笔画，useCrawlStrokes 的 extra_strokes）。书在每个余画组的第一个字头上
// 标该组余画：0 画、1 画的组不标，没有字的组跳过，「增」另成一圈。所以模板读不出的圈，可以由字头的余画补出来。
// 余画还管两件事：圈落在哪个字头上（对齐拿不准时，在候选字头里选余画等于标签的那一个），以及读出的数字对不对。
// 读不出的圈先要分清是「增」还是数字：
//  - 叠圈只有「数字」「数字＋增」两种：上圈是数字，其余是增；
//  - 页内的单圈：余画跟当前组一样是增（增补的字挂在组尾），变了才是数字；
//  - 页首的圈不知道上一组的余画：看圈里的字更像「增」还是更像那个数字（后端给出的各标签相似度）。
// 模板读出的数字与余画对不上时两者必有一错，标签留空交给读者。纯函数：给出一份改过标签的 scan。
import type { IRDocument } from "@/ir/types";
import type { L3Page } from "@/ir/layout3";
import { isNumeral, numeral, resolveRings, strokesLabel, type HeadStrokes, type RingHint } from "./circled-labels";
import type { ScanGrid, ScanRing } from "./scan-grid";

export { isNumeral, numeral, strokesLabel };

/** 页首的圈，更像「增」还是更像那个数字：胜出一方的相似度下限，不到就留给读者 */
const ALIKE_FLOOR = .4;
/** 页首的圈，那个数字还没有模板可比：「增」的相似度不到这个数就不像增，归数字 */
const ZENG_UNLIKE = .45;

/** 落点是否已定：所有最优对齐指向同一个字头，按余画选定了，或者候选只有一个 */
const decided = (hint: RingHint) => hint.certain || hint.candidates?.length === 1;

/** ``hints`` 是同一份转写、同一份原图上已经算好的提示（不带余画），给了就不再对齐一遍。 */
export function fuseRingStrokes(doc: IRDocument, page: L3Page, scan: ScanGrid, text: string, strokes: HeadStrokes, hints?: RingHint[]): ScanGrid {
  const rings = scan.rings ?? [];
  if (!rings.some((ring) => ring.label === null || isNumeral(ring.label))) return scan;
  const changes = new Map<ScanRing, ScanRing>();
  const infer = (hint: RingHint, label: string, by: "strokes" | "stack" = "strokes") =>
    changes.set(hint.ring, { ...hint.ring, label, by });
  let group: number | null = null;                       // 当前余画组的余画；页首第一个数字圈之前不知道
  const piles = hints ?? resolveRings(doc, page, scan, text);      // 余画只用来选落点和核对标签，留给最后一次对齐去做
  for (let k = 0; k < piles.length;) {
    const hints = piles;
    let end = k + 1;                                     // 一叠圈：自上而下相邻的几个
    while (end < hints.length && hints[end].stack === hints[end - 1].stack + 1) end++;
    const pile = hints.slice(k, end);
    k = end;
    if (pile.some((hint) => hint.open)) continue;           // 正在填写的圈不管
    // 页尾圈（字头在下一页）不知道余画，跟站方未收的字头一样办：按位次推定的那几条不靠余画，照旧管用
    const extra = pile[0].head === null ? null : strokes[pile[0].head]?.extra_strokes ?? null;
    const typed = pile.find((hint) => isNumeral(hint.typed));
    const read = pile.find((hint) => !hint.done && isNumeral(hint.ring.label));
    if (typed || read) {
      // 这叠圈的数字已经有了：已录的以转写为准；模板读出的与余画核对，对不上就留给读者
      if (typed) group = numeral(typed.typed!);          // 转写里录的数字就是这一组的余画
      else {
        const ring = read!, number = numeral(ring.ring.label as string), heads = ring.candidates ?? [];
        // 落点没定时不知道该核对哪个字头：候选的余画都查到了、却没有一个等于它，才算对不上
        const everyKnown = heads.length > 0 && heads.every((head) => strokes[head] != null);
        const noneFits = !heads.some((head) => strokes[head]?.extra_strokes === number);
        const clash = extra !== null && number !== extra && (ring.certain || (everyKnown && noneFits));
        if (clash) changes.set(ring.ring, { ...ring.ring, label: null, conflict: { label: ring.ring.label as string, extra } });
        // 圈里的数字就是这一组的余画；它跟字头的余画对不上时，各执一词，这一组是几画就不知道了
        group = clash ? null : number;
      }
      for (const hint of pile) if (!hint.done && hint.stack > 0 && hint.ring.label === null) infer(hint, "增", "stack");
      continue;
    }
    const unread = pile.filter((hint) => !hint.done && hint.ring.label === null);
    if (!unread.length) continue;
    if (unread.some((hint) => !decided(hint))) continue;   // 落点没定就不知道该用哪个字头的余画，留给读者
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

/** 字头的余画还没查到（查询未返回或失败）：落点拿不准的数字圈先不给数字——这时既不能在候选里选字头，
 *  也核对不了它标的是谁，把数字补上去多半补错。只动这样的圈，其余原样。 */
export function withholdUncertain(hints: readonly RingHint[]): RingHint[] {
  let changed = false;
  const out = hints.map((hint) => {
    if (hint.done || hint.pageEnd || hint.certain || !isNumeral(hint.ring.label)) return hint;
    changed = true;
    return { ...hint, withheld: true as const, insert: "#()", caret: hint.insertAt === null ? undefined : hint.insertAt + 2 };
  });
  return changed ? out : [...hints];
}

/** 一份转写上的全部圈注提示：先对齐一遍，再融合余画（读不出的按余画、叠放次序推定，读出的与余画核对），
 *  选好落点后对齐定稿。余画没给到时，落点拿不准的数字圈先不给数字。
 *  校对区给当前文本算提示、「格式化」逐个确认圈注时按补上之后的文本重算，用的都是它 */
export function ringHintsFor(doc: IRDocument, page: L3Page, scan: ScanGrid, text: string, strokes: HeadStrokes | null): RingHint[] {
  const base = resolveRings(doc, page, scan, text);
  if (!strokes) return withholdUncertain(base);
  return resolveRings(doc, page, fuseRingStrokes(doc, page, scan, text, strokes, base), text, strokes);
}

/** 余画要查的字头：每个待补的圈可能标的所有字头（落点确定时只有一个）。一次查询至多 64 个，多了的查不到 */
export function ringStrokeHeads(hints: readonly RingHint[], cap = 64): Set<string> {
  const heads = [...new Set(hints.flatMap((hint) =>
    hint.done || hint.pageEnd ? [] : hint.candidates?.length ? hint.candidates : hint.head ? [hint.head] : []))];
  return new Set(heads.sort().slice(0, cap));
}
