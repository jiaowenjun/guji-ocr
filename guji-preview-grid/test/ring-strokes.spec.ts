import { describe, expect, it } from "vitest";
import { fuseRingStrokes, isNumeral, numeral, strokesLabel } from "../src/components/dataset/ring-strokes";
import { resolveRings, ringTitle } from "../src/components/dataset/circled-labels";
import type { ScanRing, ScanGrid } from "../src/components/dataset/scan-grid";
import type { HeadwordStrokes } from "../src/components/dataset/crawl-entries";
import { parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";
import { gridFor, ringsFor } from "./helpers/scan-grid-fixture";

const laid = (source: string) => layout3(parseKangxiDocument(source))[0];
const uncircle = (source: string) => source.split("\n")
  .map((line) => line.replace(/#\([^#()\s]{1,3}\)?/g, "#").replace(/\([^#()\s]{1,3}\)/g, ""))
  .filter((line) => line.trim() !== "#").join("\n");

/** 原图上的圈读成 labels；字头的余画在 strokes 里（null = 站方未收）。返回融合后的圈与提示 */
function fused(current: string, reference: string, labels: Array<string | null>, strokes: Record<string, number | null>,
  scores: Array<Record<string, number> | undefined> = []) {
  const doc = parseKangxiDocument(current), ref = parseKangxiDocument(reference);
  const scan: ScanGrid = { ...gridFor(laid(reference)), rings: ringsFor(ref, layout3(ref)[0]).map((ring, k) => ({ ...ring, label: labels[k] ?? null, ...(scores[k] ? { scores: scores[k] } : {}) })) };
  const table: Record<string, HeadwordStrokes | null> = {};
  for (const [head, extra] of Object.entries(strokes)) table[head] = extra === null ? null : { radical: "", radical_strokes: 0, extra_strokes: extra, total_strokes: extra };
  const page = layout3(doc)[0];
  const merged = fuseRingStrokes(doc, page, scan, current, table);
  return { scan, merged, rings: merged.rings as ScanRing[], hints: resolveRings(doc, page, merged, current) };
}
const labels = (rings: ScanRing[]) => rings.map((ring) => [ring.label, ring.by ?? "template"]);

const stack = "@1\n\n#(九)(增)甲\n乙乙乙乙\n";
const single = "@1\n\n#(二)甲\n乙乙乙乙\n";
const chain = "@1\n\n#(二)甲\n乙乙\n#(增)丙\n乙乙\n#(增)丁\n乙乙\n";

describe("圈内数字 = 所标字头的余画", () => {
  it("汉字数与数互化", () => {
    expect(["一", "二", "九", "十", "十一", "十九", "二十", "二十一", "二十四"].map(numeral)).toEqual([1, 2, 9, 10, 11, 19, 20, 21, 24]);
    expect(["增", "十一二", "二二", "十十", "十二三", ""].map(numeral)).toEqual([null, null, null, null, null, null]);
    expect([2, 9, 10, 15, 20, 21, 24, 30].map(strokesLabel)).toEqual(["二", "九", "十", "十五", "二十", "二十一", "二十四", "三十"]);
    expect(isNumeral("增")).toBe(false);
  });

  it("叠圈都读不出：上圈是字头的余画，下圈按位次是增；余画不知道时上圈不猜", () => {
    const draft = uncircle(stack);
    expect(labels(fused(draft, stack, [null, null], { 甲: 9 }).rings)).toEqual([["九", "strokes"], ["增", "stack"]]);
    const four = fused(draft, stack, [null, null], { 甲: 4 });
    expect(four.hints.map((hint) => [hint.stack, hint.insert, hint.certain])).toEqual([[0, "#(四)", true], [1, "#(增)", true]]);
    expect(ringTitle(four.hints[0])).toContain("按字头「甲」的余画推定");
    expect(four.hints[0].insertAt).toBe(draft.indexOf("#甲"));
    const unknown = fused(draft, stack, [null, null], { 甲: null });
    expect(labels(unknown.rings)).toEqual([[null, "template"], ["增", "stack"]]);
    expect(ringTitle(unknown.hints[1])).toContain("按叠放次序推定");
    // 上圈读作了增：下面的圈不猜
    expect(labels(fused(draft, stack, ["增", null], { 甲: 9 }).rings)).toEqual([["增", "template"], [null, "template"]]);
  });

  it("页内的单圈：余画跟当前组一样是增，变了才是数字；0、1 画不标数字", () => {
    const draft = uncircle(chain);
    const same = fused(draft, chain, ["二", null, null], { 甲: 2, 丙: 2, 丁: 4 });
    expect(labels(same.rings)).toEqual([["二", "template"], ["增", "strokes"], ["四", "strokes"]]);
    const next = fused(draft, chain, ["二", null, null], { 甲: 2, 丙: 1, 丁: 1 });
    expect(labels(next.rings)).toEqual([["二", "template"], ["增", "strokes"], ["增", "strokes"]]);
  });

  it("页首的单圈：看圈里的字更像增还是更像那个数字", () => {
    const draft = uncircle(single);
    const alike = (scores: Record<string, number>) => fused(draft, single, [null], { 甲: 2 }, [scores]);
    expect(labels(alike({ 增: .1, 二: .6 }).rings)).toEqual([["二", "strokes"]]);
    expect(labels(alike({ 增: .66, 二: .05 }).rings)).toEqual([["增", "strokes"]]);
    // 两个都不像：留给读者
    const vague = alike({ 增: .2, 二: .25 });
    expect(vague.merged).toBe(vague.scan);
    // 那个数字还没有模板可比：只看增像不像
    expect(labels(alike({ 增: .2, 五: .5 }).rings)).toEqual([["二", "strokes"]]);
    const noTemplate = alike({ 增: .5, 五: .5 });
    expect(noTemplate.merged).toBe(noTemplate.scan);
    // 没有相似度（旧缓存）：不猜
    const stale = fused(draft, single, [null], { 甲: 2 });
    expect(stale.merged).toBe(stale.scan);
  });

  it("模板读出的数字与余画对不上：标签留空，提示里说明；对得上就照旧", () => {
    const draft = uncircle(single);
    const clash = fused(draft, single, ["九"], { 甲: 12 });
    expect(clash.rings[0]).toMatchObject({ label: null, conflict: { label: "九", extra: 12 } });
    expect(clash.hints[0]).toMatchObject({ insert: "#()", open: false });
    expect(ringTitle(clash.hints[0])).toContain("模板读作「九」，其下字头「甲」的余画是 12，两者不一致");
    const fine = fused(draft, single, ["二"], { 甲: 2 });
    expect(fine.merged).toBe(fine.scan);
    expect(ringTitle(fine.hints[0])).not.toContain("推定");
    // 余画不知道时无从核对
    const unknown = fused(draft, single, ["九"], { 甲: null });
    expect(unknown.merged).toBe(unknown.scan);
  });

  it("已录的数字圈说明当前组的余画", () => {
    const reference = "@1\n\n#(十二)(增)甲\n乙乙\n#(增)丁\n乙乙\n";
    const typed = "@1\n\n#(十二)#(增)#甲\n乙乙\n#丁\n乙乙\n";
    expect(labels(fused(typed, reference, [null, null, null], { 甲: 12, 丁: 12 }).rings)).toEqual([[null, "template"], [null, "template"], ["增", "strokes"]]);
    // 已录的圈注以转写为准，不和余画核对
    expect(fused(typed, reference, [null, null, null], { 甲: 9, 丁: 9 }).rings[0].conflict).toBeUndefined();
  });

  it("所标字头站方未收（余画不知道）：单圈留给读者，不当成增", () => {
    const draft = uncircle(single);
    const unknown = fused(draft, single, [null], { 甲: null }, [{ 增: .1, 二: .6 }]);
    expect(unknown.merged).toBe(unknown.scan);
  });

  it("页尾的圈（字头在下一页）与正在填写的圈不动", () => {
    const end = `@1\n\n#甲\n${"乙".repeat(18)}\n${"乙".repeat(18)}\n#(十九)\n`;
    const open = end.replace("#(十九)", "#()");
    const atEnd = fused(open, end, [null], {});
    expect(atEnd.merged).toBe(atEnd.scan);
    const filling = "@1\n\n#()#甲\n乙乙乙乙\n";
    const typing = fused(filling, single, [null], { 甲: 2 }, [{ 增: .1, 二: .6 }]);
    expect(typing.merged).toBe(typing.scan);
    expect(typing.hints[0].open).toBe(true);
  });

  it("没有读不出的圈、也没有数字圈可核对时不做对齐", () => {
    const only: ScanGrid = { ...gridFor(laid(stack)), rings: ringsFor(parseKangxiDocument(stack), laid(stack)).map((ring) => ({ ...ring, label: "增" })) };
    const doc = parseKangxiDocument(uncircle(stack));
    expect(fuseRingStrokes(doc, layout3(doc)[0], only, uncircle(stack), {})).toBe(only);
  });
});
