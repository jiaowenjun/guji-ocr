import { describe, expect, it } from "vitest";
import { fuseRingStrokes, isNumeral, numeral, ringStrokeHeads, strokesLabel, withholdUncertain } from "../src/components/dataset/ring-strokes";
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

/** 短样例的大列大半是空白，对齐会把整列当成未排字区而不产出小字格；末行放一点墨，字格才参与对齐 */
const inkedBottom = (g: ScanGrid) => ({ ...g, blank_cells: g.blank_cells.filter((c) => !((c.band === 0 || c.band === 1) && c.row === 23 && c.col === 0)) });

/** 原图上的圈读成 labels；字头的余画在 strokes 里（null = 站方未收）。返回融合后的圈与提示 */
function fused(current: string, reference: string, labels: Array<string | null>, strokes: Record<string, number | null>,
  scores: Array<Record<string, number> | undefined> = [], tweak: (grid: ScanGrid) => ScanGrid = (g) => g) {
  const doc = parseKangxiDocument(current), ref = parseKangxiDocument(reference);
  const scan: ScanGrid = { ...tweak(gridFor(laid(reference))), rings: ringsFor(ref, layout3(ref)[0]).map((ring, k) => ({ ...ring, label: labels[k] ?? null, ...(scores[k] ? { scores: scores[k] } : {}) })) };
  const table: Record<string, HeadwordStrokes | null> = {};
  for (const [head, extra] of Object.entries(strokes)) table[head] = extra === null ? null : { radical: "", radical_strokes: 0, extra_strokes: extra, total_strokes: extra };
  const page = layout3(doc)[0];
  const merged = fuseRingStrokes(doc, page, scan, current, table);
  return { scan, merged, rings: merged.rings as ScanRing[], hints: resolveRings(doc, page, merged, current, table) };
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

  it("落点拿不准的数字圈：候选里有余画相符的字头就不算对不上，选定之后按选定的字头核对", () => {
    // 原图一个字头槽都没认出来：圈在 甲、丙 两个候选之间拿不准
    const reference = "@1\n\n#(九)甲\n乙乙\n#丙\n乙乙\n";
    const draft = uncircle(reference);
    const noSlots = (g: ScanGrid) => ({ ...g, large_rows: g.large_rows.map(() => []) });
    const landed = fused(draft, reference, ["九"], { 甲: 8, 丙: 9 }, [], noSlots);
    expect(landed.rings[0]).toMatchObject({ label: "九" });
    expect(landed.rings[0].conflict).toBeUndefined();
    expect(landed.hints[0]).toMatchObject({ done: false, certain: true, picked: "strokes", head: "丙" });
    expect(landed.hints[0].insertAt).toBe(draft.indexOf("#丙"));
    // 候选的余画都查到了、没有一个是九：对不上，留给读者
    const clash = fused(draft, reference, ["九"], { 甲: 8, 丙: 7 }, [], noSlots);
    expect(clash.rings[0]).toMatchObject({ label: null, conflict: { label: "九", extra: 8 } });   // 按最靠前的候选记
    expect(clash.hints[0]).toMatchObject({ done: false, certain: false, insert: "#()" });
    expect(clash.hints[0].insertAt).toBe(draft.indexOf("#甲"));
    // 有候选的余画不知道（最靠前的 甲 对不上，丙 没收录）：不能说对不上，照旧带着数字、画成虚框
    const unknown = fused(draft, reference, ["九"], { 甲: 8, 丙: null }, [], noSlots);
    expect(unknown.rings[0]).toMatchObject({ label: "九" });
    expect(unknown.hints[0]).toMatchObject({ certain: false, head: "甲", candidates: ["甲", "丙"] });
  });

  it("落点拿不准的读不出的圈不推定：不知道该用哪个字头的余画", () => {
    const reference = "@1\n\n#(九)甲\n乙乙\n#丙\n乙乙\n";
    const draft = uncircle(reference);
    const noSlots = (g: ScanGrid) => ({ ...g, large_rows: g.large_rows.map(() => []) });
    const wobbling = fused(draft, reference, [null], { 甲: 9, 丙: 9 }, [], noSlots);
    expect(wobbling.merged).toBe(wobbling.scan);
    expect(wobbling.hints[0]).toMatchObject({ certain: false, candidates: ["甲", "丙"] });
    // 前面已有 二 圈定了当前组（甲 2 画）。丙 的字头槽漏认，丙 上面的读不出的圈在 丙、丁 之间拿不准：
    // 不跳过的话，会拿最靠前的候选 丙 的余画（9，不等于当前组）推成 九
    const chained = "@1\n\n#(二)甲\n乙乙\n#(九)丙\n戊戊\n#丁\n己己\n";
    const chainedGrid = (g: ScanGrid) => ({ ...g, large_rows: g.large_rows.map((rows, b) => (b === 0 ? rows.filter((r) => r !== 7 && r !== 8) : rows)) });
    const second = fused(uncircle(chained), chained, ["二", null], { 甲: 2, 丙: 9, 丁: 5 }, [], chainedGrid);
    expect(second.hints[1]).toMatchObject({ certain: false, candidates: ["丙", "丁"] });
    expect(second.rings[1]).toMatchObject({ label: null });
    // 候选只有一个字头（字头槽漏认、区间伸到了字头之后）就是定下来了，照常推定
    const top = "@1\n\n#(九)甲\n乙乙乙乙\n";
    const one = fused(uncircle(top), top, [null], { 甲: 9 }, [{ 增: .1, 九: .6 }], noSlots);
    expect(one.rings[0]).toMatchObject({ label: "九", by: "strokes" });       // 推定出来之后落点也就定了
    expect(one.hints[0]).toMatchObject({ certain: true, picked: "strokes", head: "甲", insert: "#(九)" });
  });

  it("当前组的余画跟着读出的数字走；数字跟字头的余画对不上时，这一组是几画就不知道了", () => {
    // 九 圈在 丙 上方，丙 的字头槽漏认（区间伸过字头，候选只有 丙 一个）；另一个圈在下一大列顶部、戊 的上方
    const reference = "@1\n\n#甲\n乙乙\n#(九)丙\n戊戊\n#丁\n己己\n$\n#(增)戊\n庚庚\n";
    const slotMissed = (g: ScanGrid) => inkedBottom({ ...g, large_rows: g.large_rows.map((rows, b) => (b === 0 ? rows.filter((r) => r !== 5 && r !== 6) : rows)) });
    // 丙 9 画，跟九合得上：候选只有它一个，落点就此定了；戊（9 画）还在九那一组里，它上面的圈是增
    const consistent = fused(uncircle(reference), reference, ["九", null], { 丙: 9, 戊: 9 }, [], slotMissed);
    expect(consistent.hints[0]).toMatchObject({ certain: true, picked: "strokes", head: "丙" });
    expect(consistent.rings[0]).toMatchObject({ label: "九" });
    expect(consistent.rings[1]).toMatchObject({ label: "增", by: "strokes" });
    // 丙 8 画，跟九合不上：各执一词，这一组是几画不知道，戊 上面的圈也就不推定
    const clashing = fused(uncircle(reference), reference, ["九", null], { 丙: 8, 戊: 9 }, [], slotMissed);
    expect(clashing.rings[0]).toMatchObject({ label: null, conflict: { label: "九", extra: 8 } });
    expect(clashing.rings[1]).toMatchObject({ label: null });
  });

  it("余画没查到时扣留拿不准的数字：只补空的 #()；拿得准的数字圈、增圈、读不出的圈不动", () => {
    const reference = "@1\n\n#(九)甲\n乙乙\n#丙\n乙乙\n";
    const draft = uncircle(reference);
    const noSlots = (g: ScanGrid) => ({ ...g, large_rows: g.large_rows.map(() => []) });
    const [wobbling] = fused(draft, reference, ["九"], { 甲: 9, 丙: 9 }, [], noSlots).hints;
    const [withheld] = withholdUncertain([wobbling]);
    expect(withheld).toMatchObject({ ring: wobbling.ring, certain: false, withheld: true, insert: "#()", caret: withheld.insertAt! + 2 });
    expect(ringTitle(withheld)).toContain("字头的余画还没查到，先不给数字");
    const sure = fused(uncircle(single), single, ["二"], { 甲: 2 }).hints[0];
    const zeng = fused(uncircle(stack), stack, ["增"], { 甲: 1 }).hints[0];
    const unreadRing = fused(uncircle(stack), stack, [null], { 甲: 9 }).hints[0];
    // 拿不准的增圈、拿不准的读不出的圈也不扣
    const loose = "@1\n\n#(增)甲\n乙乙\n#丙\n乙乙\n";
    const wobblingZeng = fused(uncircle(loose), loose, ["增"], {}, [], noSlots).hints[0];
    const wobblingUnread = fused(uncircle(loose), loose, [null], {}, [], noSlots).hints[0];
    expect(wobblingZeng).toMatchObject({ certain: false, insert: "#(增)" });
    expect(withholdUncertain([sure, zeng, unreadRing, wobblingZeng, wobblingUnread])).toEqual([sure, zeng, unreadRing, wobblingZeng, wobblingUnread]);
    expect(withholdUncertain([])).toEqual([]);
  });

  it("余画要查的字头：拿得准查那一个，拿不准候选都查，一次至多 64 个", () => {
    const reference = "@1\n\n#(九)甲\n乙乙\n#丙\n乙乙\n";
    const draft = uncircle(reference);
    const noSlots = (g: ScanGrid) => ({ ...g, large_rows: g.large_rows.map(() => []) });
    const hints = fused(draft, reference, ["九"], {}, [], noSlots).hints;
    expect([...ringStrokeHeads(hints)]).toEqual(["丙", "甲"]);
    const done = fused(stack, stack, ["九", "增"], { 甲: 9 }).hints;
    expect([...ringStrokeHeads(done)]).toEqual([]);
    const many = Array.from({ length: 70 }, (_, k) => ({ ...hints[0], head: String.fromCodePoint(0x4e00 + k), candidates: undefined }));
    expect(ringStrokeHeads(many).size).toBe(64);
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
    // 叠圈里有一个正在填写：整叠不动
    const half = fused("@1\n\n#(九)#()#甲\n乙乙乙乙\n", stack, ["九", null], { 甲: 9 });
    expect(half.merged).toBe(half.scan);
    expect(half.hints[1].open).toBe(true);
  });

  it("页尾的叠圈：数字圈下面读不出的圈按位次是增，字头在下一页也照推；上圈与单圈读不出留给读者", () => {
    const body = `@1\n\n#甲\n${"乙".repeat(18)}\n${"乙".repeat(18)}\n`;
    const end = `${body}#(十二)(增)\n`;
    // 上圈的数字模板读得出：已接在页尾的、还没接的都一样
    expect(labels(fused(`${body}#(十二)\n`, end, ["十二", null], {}).rings)).toEqual([["十二", "template"], ["增", "stack"]]);
    const appended = fused(body, end, ["十二", null], {});
    expect(labels(appended.rings)).toEqual([["十二", "template"], ["增", "stack"]]);
    expect(appended.hints.map((hint) => [hint.pageEnd, hint.insert.trim(), ringTitle(hint)])).toEqual([
      [true, "#(十二)", expect.stringContaining("圈在页尾，字头在下一页")],
      [true, "#(增)", expect.stringContaining("按叠放次序推定")],
    ]);
    // 上圈也读不出：上圈留给读者，下圈照推
    expect(labels(fused(body, end, [null, null], {}).rings)).toEqual([[null, "template"], ["增", "stack"]]);
    // 单圈读不出：没有字头就没有余画，不猜
    const alone = fused(body, `${body}#(十九)\n`, [null], {});
    expect(alone.merged).toBe(alone.scan);
  });

  it("没有读不出的圈、也没有数字圈可核对时不做对齐", () => {
    const only: ScanGrid = { ...gridFor(laid(stack)), rings: ringsFor(parseKangxiDocument(stack), laid(stack)).map((ring) => ({ ...ring, label: "增" })) };
    const doc = parseKangxiDocument(uncircle(stack));
    expect(fuseRingStrokes(doc, layout3(doc)[0], only, uncircle(stack), {})).toBe(only);
  });
});
