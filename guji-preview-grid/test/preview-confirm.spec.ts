// 「格式化」先确认页上的预览（未录的圈注、缺的 *）：与逐个左键的结果相同、报给自动保存的改动能逐条核对、通知说得清。纯函数。
import { describe, expect, it, vi } from "vitest";
import { resolveRings, type RingHint } from "../src/components/dataset/circled-labels";
import { ringPreview } from "../src/components/dataset/ring-previews";
import {
  acceptPreviews, acceptRingPreviews, acceptStarPreviews, RING_CONFIRM_EVENT, ringAcceptNote, ringConfirmChanges,
  STAR_CONFIRM_EVENT, starAcceptNote, starConfirmChanges, previewConfirmChanges, previewConfirmNotes,
} from "../src/components/dataset/preview-confirm";
import { findMissingStars, type MissingStarHint } from "../src/components/dataset/missing-stars";
import { ringHintsFor } from "../src/components/dataset/ring-strokes";
import type { ScanGrid } from "../src/components/dataset/scan-grid";
import { parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";
import { planHistory, replayHistory } from "../scripts/dataset-save-plugin";
import { gridFor, ringsFor } from "./helpers/scan-grid-fixture";

const laid = (source: string) => layout3(parseKangxiDocument(source))[0];
/** 用 reference（完整转写）的原图去检查 current 这份转写 */
const find = (current: string, reference: string) => {
  const doc = parseKangxiDocument(current), ref = parseKangxiDocument(reference);
  const scan: ScanGrid = { ...gridFor(laid(reference)), rings: ringsFor(ref, laid(reference)) };
  return resolveRings(doc, laid(current), scan, current);
};
/** 去掉圈注，字头留一个 #（同一叠里不带 # 的圈注一并去掉） */
const uncircled = (source: string) => source.replace(/#\([^#()\s]+\)?/g, "#").replace(/\([^#()\s]{1,3}\)/g, "");
/** 一份文本上的全部提示，与校对区同一套计算；labels 改写原图读出的标签 */
const hintsOf = (source: string, labels: Record<number, string | null> = {}) => {
  const ref = parseKangxiDocument(reference);
  const scan: ScanGrid = { ...gridFor(laid(reference)), rings: ringsFor(ref, laid(reference), labels) };
  return ringHintsFor(parseKangxiDocument(source), laid(source), scan, source, {});
};
/** 逐处依次施行 */
const applied = (text: string, inserts: readonly { at: number; text: string }[]) =>
  inserts.reduce((out, { at, text: insert }) => out.slice(0, at) + insert + out.slice(at), text);
/** 自上而下逐个左键：每点一个，按补上之后的文本重算提示，再点下一个 */
const clickAll = (source: string, labels: Record<number, string | null> = {}) => {
  let current = source;
  for (let guard = 0; guard < 20; guard++) {
    const next = hintsOf(current, labels).find((hint) => !hint.done && !hint.open && hint.insertAt !== null);
    if (!next) return current;
    current = applied(current, [{ at: next.insertAt!, text: next.insert }]);
  }
  throw new Error("点不完");
};

// 右起第 1 大列：圈注 九、增 叠在字头 甲 上；第 2 大列：圈注 十二 在字头 丁 上
const reference = "@1\n\n#(九)(增)甲\n乙乙乙乙乙乙$\n#(十二)丁\n戊戊戊戊戊戊\n";
const draft = uncircled(reference);
const accepted = `@1\n\n#(九)#(增)#甲\n乙乙乙乙乙乙$\n#(十二)#丁\n戊戊戊戊戊戊\n`;

describe("确认所有圈注预览（点格式化时先做的一步）", () => {
  const accept = (source: string, labels: Record<number, string | null> = {}) =>
    acceptRingPreviews(source, hintsOf(source, labels), (next) => hintsOf(next, labels));
  /** 只留 [已录, 待填] */
  const state = (source: string, labels: Record<number, string | null> = {}) =>
    hintsOf(source, labels).map((hint) => [hint.done, hint.open === true]); // 已录的没有 open 这一项

  it("读得出标签的：逐个补上，与按最初那批提示一次拼出来的相同（渲染图排的就是这份文本）；补上后三个圈都已录", () => {
    const done = accept(draft);
    expect(done).toMatchObject({ count: 3, empty: 0, uncertain: 0 });
    expect(done.text).toBe(accepted);
    expect(done.text).toBe(ringPreview(draft, hintsOf(draft))!.text);
    expect(done.text).toBe(clickAll(draft));
    // 位置是前面几处补上之后的：同一处先上圈、再下圈，然后是第 2 大列的
    const [head, ding] = [draft.indexOf("#甲"), draft.indexOf("#丁")];
    expect(done.inserts).toEqual([
      { at: head, text: "#(九)" }, { at: head + "#(九)".length, text: "#(增)" }, { at: ding + "#(九)#(增)".length, text: "#(十二)" },
    ]);
    expect(applied(draft, done.inserts)).toBe(accepted);
    expect(state(done.text)).toEqual([[true, false], [true, false], [true, false]]);
  });

  it("一叠圈里上圈读不出、下圈按位次推定为增：与逐个左键相同——上圈补了空的 #()，下圈的推定就不再给，也补空的 #()", () => {
    // 最初的提示（渲染图照它排）：上圈 #()、下圈 #(增)。一次拼出来会是 #()#(增)，之后对齐会把 增 记到上圈头上
    expect(hintsOf(draft, { 0: null }).filter((hint) => !hint.done).map((hint) => hint.insert)).toEqual(["#()", "#(增)", "#(十二)"]);
    expect(ringPreview(draft, hintsOf(draft, { 0: null }))!.text).toContain("#(○)#(增)");
    const done = accept(draft, { 0: null });
    expect(done.inserts.map(({ text }) => text)).toEqual(["#()", "#()", "#(十二)"]);
    expect(done).toMatchObject({ count: 3, empty: 2 });
    expect(done.text).toContain("#()#()#甲");
    expect(done.text).toBe(clickAll(draft, { 0: null }));
    // 两个空的 #() 各对着一个圈，等读者填；十二 已录
    expect(state(done.text, { 0: null })).toEqual([[false, true], [false, true], [true, false]]);
  });

  it("重算之后：已录的、找不到落点的不补；补过一次仍是待补的也不重复补", () => {
    const [nine, zeng, twelve] = find(draft, reference).filter((hint) => !hint.done) as [RingHint, RingHint, RingHint];
    const once = acceptRingPreviews(draft, [nine, zeng, twelve], () => [nine, { ...zeng, done: true }, { ...twelve, insertAt: null }]);
    expect(once).toMatchObject({ count: 1, empty: 0, uncertain: 0 });
    expect(once.inserts).toEqual([{ at: nine.insertAt, text: "#(九)" }]);
    expect(once.text).toBe(applied(draft, once.inserts));
    const recompute = vi.fn(() => []);
    expect(acceptRingPreviews(draft, [{ ...nine, done: true }, { ...zeng, open: true }, { ...twelve, insertAt: null }], recompute))
      .toEqual({ text: draft, inserts: [], count: 0, empty: 0, uncertain: 0 });
    expect(recompute).not.toHaveBeenCalled();
  });

  it("页尾的圈接在页尾；叠放的两个都没录时同一列上下各一行，补上后都已录", () => {
    const tail = `@1\n\n#甲\n${"乙".repeat(18)}\n${"乙".repeat(18)}\n`;
    const withBoth = `${tail}#(十九)\n#(增)\n`;
    const pending = find(tail, withBoth).filter((hint) => !hint.done);
    expect(pending.map((hint) => hint.insert)).toEqual(["#(十九)\n", "#(增)\n"]);
    const done = acceptRingPreviews(tail, pending, (source) => find(source, withBoth));
    expect(done.text).toBe(withBoth);
    expect(done.inserts.map(({ at, text }) => [at, text])).toEqual([[tail.length, "#(十九)\n"], [withBoth.length - "#(增)\n".length, "#(增)\n"]]);
    expect(find(done.text, withBoth).map((hint) => hint.done)).toEqual([true, true]);
    // 文本末尾没有换行的：第一个圈注前先换行
    const open = tail.trimEnd();
    const reopened = acceptRingPreviews(open, find(open, withBoth), (source) => find(source, withBoth));
    expect(reopened.inserts).toEqual([{ at: open.length, text: "\n#(十九)\n" }, { at: withBoth.length - "#(增)\n".length, text: "#(增)\n" }]);
    expect(reopened.text).toBe(withBoth);
  });

  it("报给自动保存的改动：每一处一条、事件名 input.ring-confirm；服务端逐条施行能核对上，草稿变动历史里是逐处的 edit", () => {
    const done = accept(draft);
    const changes = ringConfirmChanges(done, 7);
    expect(changes).toEqual(done.inserts.map(({ at, text }) => ({ ops: [{ from: at, to: at, insert: text }], event: RING_CONFIRM_EVENT, t: 7 })));
    expect(RING_CONFIRM_EVENT).toBe("input.ring-confirm"); // 与逐个左键的 input.hint 不是同一个事件名
    // 依次施行后的三个状态：两处叠放的先上圈后下圈
    const states = [draft, applied(draft, done.inserts.slice(0, 1)), applied(draft, done.inserts.slice(0, 2)), accepted];
    const records = planHistory({ disk: draft, content: done.text, changes, lastHash: null, now: 8 });
    expect(records.map((record) => record.k)).toEqual(["baseline", "edit", "edit", "edit"]);
    expect(records.slice(1).map((record) => (record.k === "edit" ? record.event : null))).toEqual([RING_CONFIRM_EVENT, RING_CONFIRM_EVENT, RING_CONFIRM_EVENT]);
    // 对不上就不是逐处的 edit：改写后的文本与改动对不上时，服务端只记一份全文
    const mismatch = planHistory({ disk: draft, content: accepted + "\n", changes, lastHash: null, now: 8 });
    expect(mismatch.map((record) => record.k)).toEqual(["baseline", "text"]);
    expect(replayHistory(records.map((record) => JSON.stringify(record))).map((state) => state.text)).toEqual(states);
  });

  it("操作通知里说明这一步：确认了几处，哪些还要人来处理", () => {
    expect(ringAcceptNote(accept(draft))).toBe("先确认 3 处圈注");
    expect(ringAcceptNote(accept(draft, { 0: null }))).toBe("先确认 3 处圈注（2 处补的是空的 #()，标签待填）");
    const [nine] = find(draft, reference).filter((hint) => !hint.done) as [RingHint];
    const fuzzy = acceptRingPreviews(draft, [{ ...nine, certain: false }], () => []);
    expect(fuzzy).toMatchObject({ count: 1, uncertain: 1, empty: 0 });
    expect(ringAcceptNote(fuzzy)).toBe("先确认 1 处圈注（1 处落点拿不准，请核对位置）");
    expect(ringAcceptNote(acceptRingPreviews(draft, [{ ...nine, certain: false, insert: "#()" }], () => [])))
      .toBe("先确认 1 处圈注（1 处补的是空的 #()，标签待填；1 处落点拿不准，请核对位置）");
  });
});

describe("确认缺 * 的预览", () => {
  // 右起第 1 大列：字头 甲，注文「又」前缺一个 *；第 2 大列：字头 乙，注文「又」前也缺一个
  const full = "@1\n\n#甲\n乙乙乙*又乙乙乙$\n#乙\n丙丙丙*又丙丙丙\n";
  const starless = full.replaceAll("*", "");
  const fuzzy = "@1\n\n#甲\n乙乙*乙乙\n#乙\n丙\n";
  /** 用 full 的原图去检查 source 上的缺 * 提示 */
  const starsOf = (source: string, reference = full): MissingStarHint[] =>
    findMissingStars(parseKangxiDocument(source), laid(source), gridFor(laid(reference)), source);
  const acceptStars = (source: string, reference = full) =>
    acceptStarPreviews(source, starsOf(source, reference), (next) => starsOf(next, reference));
  /** 从上到下逐个左键：每点一个，按补上之后的文本重算提示，再点下一个 */
  const clickStars = (source: string, reference = full) => {
    let current = source;
    for (let guard = 0; guard < 20; guard++) {
      const next = starsOf(current, reference)[0];
      if (!next) return current;
      current = current.slice(0, next.insertAt) + "*".repeat(next.count) + current.slice(next.insertAt);
    }
    throw new Error("点不完");
  };

  it("逐处补上，与逐个左键点完相同；补上后不再有提示", () => {
    expect(starsOf(starless).map((hint) => [hint.certain, hint.count])).toEqual([[true, 1], [true, 1]]);
    const done = acceptStars(starless);
    expect(done).toMatchObject({ count: 2, uncertain: 0 });
    expect(done.text).toBe(full);
    expect(done.inserts).toEqual([{ at: starless.indexOf("又"), text: "*" }, { at: full.lastIndexOf("*"), text: "*" }]);
    expect(applied(starless, done.inserts)).toBe(full);
    expect(starsOf(done.text)).toEqual([]);
    expect(clickStars(starless)).toBe(full);
  });

  it("一处缺两个 *：提示合成一处，点一下补两个，这里也一次补两个", () => {
    const twin = "@1\n\n#甲\n乙乙**乙乙\n";
    const source = twin.replaceAll("*", "");
    expect(starsOf(source, twin).map((hint) => [hint.certain, hint.count])).toEqual([[true, 2]]);
    const done = acceptStarPreviews(source, starsOf(source, twin), () => []);
    expect(done).toMatchObject({ count: 1, uncertain: 0 });
    expect(done.inserts).toEqual([{ at: source.indexOf("乙") + 2, text: "**" }]); // 两个乙之后
    expect(done.text).toBe(twin);
    expect(clickStars(source, twin)).toBe(twin);
  });

  it("落点拿不准的照左键补在候选区间的开头，另行计数", () => {
    const source = fuzzy.replace("*", "乙乙");
    const [hint] = starsOf(source, fuzzy);
    expect(hint!.certain).toBe(false);
    const done = acceptStarPreviews(source, [hint], () => []);
    expect(done).toMatchObject({ count: 1, uncertain: 1 });
    expect(done.inserts).toEqual([{ at: hint!.insertAt, text: "*" }]);
    expect(done.text).toBe(clickStars(source, fuzzy));
  });

  it("先圈注、后缺 *：缺 * 的提示从补了圈注的文本上现算（渲染图那一层就是在这份文本上对的）", () => {
    const full = "@1\n\n#(增)甲\n乙乙乙*又乙乙乙\n";
    // 圈注按逐个左键的写法补（自带 #），* 补在补了圈注的文本里
    const both = full.replace("#(增)", "#(增)#");
    const none = full.replace("#(增)", "#").replace("*", "");
    const ringHints = (source: string): RingHint[] => {
      const ref = parseKangxiDocument(both);
      const scan: ScanGrid = { ...gridFor(laid(both)), rings: ringsFor(ref, laid(both)) };
      return ringHintsFor(parseKangxiDocument(source), laid(source), scan, source, {});
    };
    const done = acceptPreviews(none, ringHints(none), ringHints, (source) => starsOf(source, both));
    expect(done.rings.count).toBe(1);
    expect(done.stars).toMatchObject({ count: 1, uncertain: 0 });
    expect(done.stars.text).toBe(both);
    // * 的位置在补了圈注之后的文本里
    expect(done.stars.inserts).toEqual([{ at: none.indexOf("又") + "#(增)".length, text: "*" }]);
    // 先按真实文本算的 * 再挪位置是另一回事：这里从头就是在补了圈注的文本上对的
    expect(applied(done.rings.text, done.stars.inserts)).toBe(both);
  });

  it("报给自动保存的改动：先圈注、后缺 *，事件名各自不同；服务端逐条施行能核对上", () => {
    const done = acceptStars(starless);
    const changes = starConfirmChanges(done, 7);
    expect(changes).toEqual(done.inserts.map(({ at, text }) => ({ ops: [{ from: at, to: at, insert: text }], event: STAR_CONFIRM_EVENT, t: 7 })));
    expect(STAR_CONFIRM_EVENT).toBe("input.star-confirm"); // 与逐个左键的 input.hint 不是同一个事件名
    const records = planHistory({ disk: starless, content: done.text, changes, lastHash: null, now: 8 });
    expect(records.map((record) => record.k)).toEqual(["baseline", "edit", "edit"]);
    expect(replayHistory(records.map((record) => JSON.stringify(record))).map((state) => state.text))
      .toEqual([starless, starless.slice(0, done.inserts[0]!.at) + "*" + starless.slice(done.inserts[0]!.at), full]);
    const [ring] = find(draft, reference).filter((hint) => !hint.done) as [RingHint];
    const both = previewConfirmChanges({
      rings: acceptRingPreviews(draft, [ring], () => [{ ...ring, done: true }]),
      stars: done,
    }, 7);
    expect(both.map((change) => [change.event, change.ops[0]!.insert])).toEqual([["input.ring-confirm", "#(九)"], ["input.star-confirm", "*"], ["input.star-confirm", "*"]]);
  });

  it("操作通知里说明这一步", () => {
    expect(starAcceptNote(acceptStars(starless))).toBe("补上 2 处缺的 *");
    const [hint] = starsOf(fuzzy.replace("*", "乙乙"), fuzzy);
    expect(starAcceptNote(acceptStarPreviews(fuzzy.replace("*", "乙乙"), [hint!], () => []))).toBe("补上 1 处缺的 *（1 处落点拿不准，请核对位置）");
    const none = { text: "", inserts: [], count: 0, uncertain: 0 };
    expect(previewConfirmNotes({ rings: none, stars: acceptStars(starless) })).toEqual(["先补上 2 处缺的 *"]); // 只有缺 * 时带「先」
    // 两类都有：「先」只在圈注那一条的前面，缺 * 的接在后面
    const [ring] = find(draft, reference).filter((hint) => !hint.done) as [RingHint];
    expect(previewConfirmNotes({ rings: acceptRingPreviews(draft, [ring], () => [{ ...ring, done: true }]), stars: acceptStars(starless) }))
      .toEqual(["先确认 1 处圈注", "补上 2 处缺的 *"]);
    const all = acceptRingPreviews(draft, find(draft, reference), (next) => find(next, reference));
    expect(previewConfirmNotes({ rings: all, stars: { text: "", inserts: [], count: 0, uncertain: 0 } })).toEqual(["先确认 3 处圈注"]);
  });
});
