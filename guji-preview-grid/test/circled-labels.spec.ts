import { describe, expect, it } from "vitest";
import { resolveRings, ringTitle, scanBand, type HeadStrokes } from "../src/components/dataset/circled-labels";
import type { ScanGrid } from "../src/components/dataset/scan-grid";
import { parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";
import { gridFor, ringsFor } from "./helpers/scan-grid-fixture";

const laid = (source: string) => layout3(parseKangxiDocument(source))[0];
/** 用 reference（完整转写）的原图去检查 current 这份转写 */
const find = (current: string, reference = current, tweak: (grid: ScanGrid) => ScanGrid = (g) => g, strokes?: HeadStrokes) => {
  const doc = parseKangxiDocument(current), ref = parseKangxiDocument(reference);
  const grid = tweak({ ...gridFor(laid(reference)), rings: ringsFor(ref, laid(reference)) });
  return resolveRings(doc, layout3(doc)[0], grid, current, strokes);
};
const at = (source: string, needle: string, from = 0) => source.indexOf(needle, from);
/** 去掉圈注：字头簇留一个 #；只剩 # 的行删掉（单独的 # 是一列空大字） */
const uncircle = (source: string) => source.split("\n")
  .map((line) => line.replace(/#\([^#()\s]{1,3}\)?/g, "#").replace(/\([^#()\s]{1,3}\)/g, ""))
  .filter((line) => line.trim() !== "#").join("\n");
const pending = (source: string, reference = source, tweak?: (grid: ScanGrid) => ScanGrid, strokes?: HeadStrokes) =>
  find(source, reference, tweak, strokes).filter((hint) => !hint.done);
/** 按提示插入之后得到的文本 */
const applied = (source: string, hint: { insertAt: number | null; insert: string }) =>
  hint.insertAt === null ? source : source.slice(0, hint.insertAt) + hint.insert + source.slice(hint.insertAt!);

// 一条大列：圈注 + 字头 + 两小列文字。
const one = "@1\n\n#(增)甲\n乙乙乙乙*又乙乙\n丙丙丙丙\n";
// 两条大列（行尾 $ 是大列界），各有一个圈注和字头。
const two = "@1\n\n#(增)甲\n乙乙乙乙乙乙\n丙丙丙丙丙丙$\n#(二)丁\n戊戊戊戊戊戊\n";

describe("原图圈注 → 转写里的圈注", () => {
  it("已录入的圈注不再提示", () => {
    expect(find(one).map((hint) => [hint.done, hint.insert, hint.stack])).toEqual([[true, "#(增)", 0]]);
    expect(find(two).every((hint) => hint.done)).toBe(true);
    expect(find("@1\n\n#甲\n乙乙乙乙\n")).toEqual([]);
  });

  it("删去圈注：指向字头之前，补上即恢复原文", () => {
    const edited = uncircle(one);
    const [hint] = pending(edited, one);
    expect(hint).toMatchObject({ done: false, certain: true, insert: "#(增)", stack: 0 });
    expect(hint.insertAt).toBe(at(edited, "#甲"));
    expect(applied(edited, hint)).toBe("@1\n\n#(增)#甲\n乙乙乙乙*又乙乙\n丙丙丙丙\n"); // 长写法，格式化会并成字头簇
    expect(ringTitle(hint)).toContain("左键在字头前补 #(增)");
  });

  it("叠放圈按自上而下的次序插到已有的圈注之间", () => {
    const reference = "@1\n\n#(九)(增)甲\n乙乙乙乙\n";
    const lower = "@1\n\n#(增)甲\n乙乙乙乙\n";
    const [upper] = pending(lower, reference);
    expect(upper).toMatchObject({ stack: 0, insert: "#(九)", certain: true });
    expect(upper.insertAt).toBe(at(lower, "#(增)"));
    const upperTyped = reference.replace("(增)", "");
    const [low] = pending(upperTyped, reference);
    expect(low).toMatchObject({ stack: 1, insert: "#(增)", certain: true });
    expect(applied(upperTyped, low)).toBe("@1\n\n#(九)#(增)甲\n乙乙乙乙\n");
  });

  it("旧写法：圈注独占一行、叠在字头行上方", () => {
    const reference = "@1\n\n#(九)\n#(增)\n#甲\n乙乙乙乙\n";
    const lower = reference.replace("#(九)\n", "");
    const [hint] = pending(lower, reference);
    expect(hint.insertAt).toBe(at(lower, "#(增)"));
    expect(applied(lower, hint)).toBe("@1\n\n#(九)#(增)\n#甲\n乙乙乙乙\n");
    const none = reference.replace("#(九)\n", "").replace("#(增)\n", "");
    expect(pending(none, reference).map((hint) => hint.stack)).toEqual([0, 1]);
  });

  it("草稿没有圈、大列界也与原图不同：每个圈各指向自己的字头", () => {
    // 草稿按容量流成一条大列，原图是两条
    const draft = "@1\n\n#甲\n乙乙乙乙乙乙\n丙丙丙丙丙丙\n#丁\n戊戊戊戊戊戊\n";
    const hints = pending(draft, two);
    expect(hints.map((hint) => [hint.ring.band, hint.insert, hint.certain])).toEqual([[0, "#(增)", true], [1, "#(二)", true]]);
    expect(hints[0].insertAt).toBe(at(draft, "#甲"));
    expect(hints[1].insertAt).toBe(at(draft, "#丁"));
    for (const hint of hints) {
      const after = applied(draft, hint);
      expect(after.slice(hint.insertAt, hint.insertAt + hint.insert.length + 1)).toBe(`${hint.insert}#`);
    }
  });

  it("带尾的圈：圈在大列末尾，字头在下一大列顶部", () => {
    const reference = `@1\n\n#甲\n${"乙".repeat(20)}\n${"乙".repeat(20)}\n#(增)\n\n#丁\n戊戊戊戊\n`;
    expect(laid(reference).bands[0].rows).toBe(24);
    const draft = reference.replace("#(增)\n", "");
    const [hint] = pending(draft, reference);
    expect(hint).toMatchObject({ insert: "#(增)", certain: true });
    expect(hint.insertAt).toBe(at(draft, "#丁"));
  });

  it("没有圈也没有 * 的草稿同样落对", () => {
    const draft = uncircle(one).replace("*", "");
    const [hint] = pending(draft, one);
    expect(hint).toMatchObject({ certain: true, insertAt: at(draft, "#甲") });
  });

  it("居中的古文标签：圈注补在字头前，标签不动", () => {
    const reference = "@1\n\n#(增)一，古文：#弌\n乙乙乙乙\n";
    const draft = "@1\n\n#一\n古文：\n#弌\n乙乙乙乙\n";
    const [hint] = pending(draft, reference);
    expect(hint).toMatchObject({ certain: true, insertAt: at(draft, "#一") });
  });

  it("页尾的圈：字头在下一页，圈注独占一行接在页尾，叠放的依次接上", () => {
    const reference = `@1\n\n#甲\n${"乙".repeat(18)}\n${"乙".repeat(18)}\n#(十九)\n#(增)\n`;
    expect(laid(reference).bands[0].rows).toBe(24);
    const draft = reference.replace("#(十九)\n", "").replace("#(增)\n", "");
    const [first, second] = pending(draft, reference);
    expect(first).toMatchObject({ stack: 0, insert: "#(十九)\n", insertAt: draft.length, pageEnd: true, certain: true });
    expect(ringTitle(first)).toContain("圈在页尾，字头在下一页");
    expect(second).toMatchObject({ stack: 1, insert: "#(增)\n", insertAt: draft.length, pageEnd: true });
    const typed = applied(draft, first);
    const [next] = pending(typed, reference);
    expect(applied(typed, next)).toBe(reference);
    // 文本不以换行结尾时先补换行
    const open = draft.trimEnd();
    expect(pending(open, reference)[0].insert).toBe("\n#(十九)\n");
  });

  it("标签读不出：光标停在括号里", () => {
    const edited = uncircle(one);
    const [hint] = find(edited, one, (g) => ({ ...g, rings: g.rings!.map((ring) => ({ ...ring, label: null })) }));
    expect(hint.caret).toBe(hint.insertAt! + hint.insert.indexOf(")"));
    expect(applied(edited, hint)[hint.caret!]).toBe(")");
  });

  it("原图大字槽有杂检不影响；槽漏检时仍指向其后的字头，只是落点不确定", () => {
    const edited = uncircle(one);
    const extra = pending(edited, one, (g) => ({ ...g, large_rows: [[0, 1, 2, 3, 8, 9], ...g.large_rows.slice(1)] }));
    expect(extra).toHaveLength(1);
    expect(extra[0]).toMatchObject({ certain: true, insertAt: at(edited, "#甲") });
    const missing = pending(edited, one, (g) => ({ ...g, large_rows: [[], ...g.large_rows.slice(1)] }));
    expect(missing).toHaveLength(1);
    expect(missing[0]).toMatchObject({ certain: false, insertAt: at(edited, "#甲") });
  });

  it("圈前转写多几个格、字头后原图多几个格：吸收格的差异，不把圈注和字头一并丢掉", () => {
    // 圈前转写比原图多 12 个格、字头后原图比转写多 8 个格。把圈、槽、圈注、字头一并丢掉（旧代价合计 10），
    // 两头的格就都对上了；照实对齐要丢 20 个格（60）。锚点的代价须贵过这些格，算法才吸收差异。
    const reference = "@1\n\n#甲\n乙丙丁戊\n戊丁丙乙\n#(增)己\n庚辛壬癸\n癸壬辛庚\n甲乙丙丁\n丁丙乙甲\n";
    const edited = reference.replace("乙丙丁戊\n戊丁丙乙\n", "乙丙丁戊甲乙丙丁戊己\n戊丁丙乙丁丙乙甲乙丙丁\n")
      .replace("甲乙丙丁\n丁丙乙甲\n", "");
    expect(find(edited, reference).map((hint) => [hint.done, hint.certain])).toEqual([[true, true]]);
  });

  it("没有一个槽位、墨迹零散的大列是透印或污点，不产出单元；排满字的照常", () => {
    const grid = gridFor(laid("@1\n\n#甲\n乙乙乙乙\n"));
    expect(scanBand(grid, 5, 24)).toEqual([]);                                  // 整列报空
    const specks = { ...grid, blank_cells: grid.blank_cells.filter((cell) => cell.band !== 5 || (cell.row * 2 + cell.col) % 3 === 0) };
    expect(scanBand(specks, 5, 24)).toEqual([]);                                 // 三分之二零星报有墨
    const printed = { ...grid, blank_cells: grid.blank_cells.filter((cell) => cell.band !== 5 || cell.row >= 20) };
    expect(scanBand(printed, 5, 24)).toHaveLength(40);                           // 排到第 20 行，其后未排字
  });

  it("空的 #() 已经补在那里：同一个圈不再补，只把光标放回括号里；填上标签即算已录", () => {
    const edited = uncircle(one);
    const unread = find(edited, one, (g) => ({ ...g, rings: g.rings!.map((ring) => ({ ...ring, label: null })) }));
    const typed = applied(edited, unread[0]);
    expect(typed).toBe(edited.replace("#甲", "#()#甲"));
    const [again] = find(typed, one, (g) => ({ ...g, rings: g.rings!.map((ring) => ({ ...ring, label: null })) }));
    expect(again).toMatchObject({ done: false, open: true, insertAt: edited.indexOf("#甲"), caret: edited.indexOf("#甲") + 2 });
    expect(ringTitle(again)).toContain("已补上空的 #()");
    expect(find(typed.replace("#()", "#(增)"), one)[0].done).toBe(true);
    // 页尾同理
    const end = `@1\n\n#甲\n${"乙".repeat(18)}\n${"乙".repeat(18)}\n#(十九)\n`;
    const pageEnd = end.replace("#(十九)", "#()");
    const [last] = find(pageEnd, end, (g) => ({ ...g, rings: g.rings!.map((ring) => ({ ...ring, label: null })) }));
    // #() 是排在圈之后的两个大字，所以这里走的也是上面的分支
    expect(last).toMatchObject({ open: true, insertAt: pageEnd.length - 4, caret: pageEnd.length - 2 });
  });

  it("读不出的标签补 #()；读出的标签与已录的不同仍算已录", () => {
    const edited = uncircle(one);
    const [unknown] = find(edited, one, (g) => ({ ...g, rings: g.rings!.map((ring) => ({ ...ring, label: null })) }));
    expect(unknown).toMatchObject({ done: false, insert: "#()", insertAt: at(edited, "#甲") });
    expect(find(one, one, (g) => ({ ...g, rings: g.rings!.map((ring) => ({ ...ring, label: "古" })) }))[0].done).toBe(true);
  });

  it("字头簇里的连写变体：圈在变体上方时补在变体前", () => {
    const reference = "@1\n\n#丶#(二)宔\n乙乙乙乙\n";
    const draft = uncircle(reference);
    const [hint] = pending(draft, reference);
    expect(hint.insertAt).toBe(at(draft, "#宔"));
  });

  it("找不到对应的字头时不给落点；版式不是 8×12 时只报圈", () => {
    const onlyRing = "@1\n\n乙乙乙乙\n";
    const doc = parseKangxiDocument(onlyRing), ref = parseKangxiDocument(one);
    const grid = { ...gridFor(laid(one)), rings: ringsFor(ref, laid(one)) };
    const hints = resolveRings(doc, layout3(doc)[0], grid, onlyRing);
    expect(hints).toHaveLength(1);
    expect(hints[0]).toMatchObject({ done: false, insertAt: null, certain: false, head: null, typed: null });
    expect(ringTitle(hints[0])).toContain("找不到对应的字头");
    const narrow = { ...grid, large_rows: undefined, centered_rows: undefined };
    expect(resolveRings(doc, layout3(doc)[0], narrow, onlyRing)[0].insertAt).toBeNull();
    const other = layout3({ ...doc, meta: { ...doc.meta, layout: { ...doc.meta.layout!, expectedBands: 4 } } })[0];
    expect(resolveRings({ ...doc, meta: { ...doc.meta, layout: { ...doc.meta.layout!, expectedBands: 4 } } }, other, grid, onlyRing))
      .toMatchObject([{ done: false, insertAt: null }]);
  });

  // 叠圈 (九)(增)：只让其中一个圈读不出
  const stack = "@1\n\n#(九)(增)甲\n乙乙乙乙\n";
  const unread = (...which: number[]) => (g: ScanGrid) =>
    ({ ...g, rings: g.rings!.map((ring, k) => ({ ...ring, label: which.includes(k) ? null : ring.label })) });

  it("叠圈里的下圈读不出：填进去的上圈标签归上圈，不会再提示一遍", () => {
    const edited = uncircle(stack);
    const [top] = find(edited, stack, unread(1));
    expect(top).toMatchObject({ stack: 0, insert: "#(九)", insertAt: at(edited, "#甲") });
    const typed = applied(edited, top);                                 // #(九)#甲
    const [done, low] = find(typed, stack, unread(1));
    expect(done).toMatchObject({ done: true, head: "甲", typed: "九" });
    expect(low).toMatchObject({ stack: 1, done: false, insert: "#()", insertAt: at(typed, "#甲") });
  });

  it("叠圈里的上圈读不出：补了上圈空的 #() 之后，下圈补在它后面", () => {
    const edited = uncircle(stack);
    const [top] = find(edited, stack, unread(0));
    expect(top).toMatchObject({ stack: 0, insert: "#()", insertAt: at(edited, "#甲") });
    const typed = applied(edited, top);                                 // #()#甲
    const [open, low] = find(typed, stack, unread(0));
    expect(open).toMatchObject({ open: true, insertAt: at(typed, "#()") });
    expect(ringTitle(open)).toContain("已补上空的 #()");
    expect(applied(typed, low)).toBe("@1\n\n#()#(增)#甲\n乙乙乙乙\n");
    const both = applied(typed, low);
    const [still, done] = find(both, stack, unread(0));
    expect(still).toMatchObject({ open: true, insertAt: at(both, "#()"), done: false });
    expect(done).toMatchObject({ done: true, typed: "增", head: "甲" });
  });

  it("一叠圈都读不出：先补的 #() 是上面那个的，下圈补在它后面；上圈填上标签才算已录", () => {
    const edited = uncircle(stack);
    const [top] = find(edited, stack, unread(0, 1));
    expect(top.insert).toBe("#()");
    const typed = applied(edited, top);                                 // #()#甲
    const [open, next] = find(typed, stack, unread(0, 1));
    expect(open).toMatchObject({ stack: 0, open: true, insertAt: at(typed, "#()") });
    expect(next.insertAt).toBe(at(typed, "#甲"));
    const both = applied(typed, next);                                  // #()#()#甲
    expect(find(both, stack, unread(0, 1)).map((hint) => [hint.stack, hint.open, hint.insertAt])).toEqual([[0, true, at(both, "#()#()#甲")], [1, true, at(both, "#()#()#甲") + 3]]);
    const filled = both.replace("#()", "#(十二)");                      // 上面那个填了标签
    const [done, low2] = find(filled, stack, unread(0, 1));
    expect(done).toMatchObject({ stack: 0, done: true, typed: "十二" }); // 标签归上圈，不是下圈
    expect(low2).toMatchObject({ stack: 1, done: false, open: true });
    // 先补下圈再补上圈：上圈的 #() 落在下圈之前
    const lower = "@1\n\n#(增)#甲\n乙乙乙乙\n";
    const [upper] = find(lower, stack, unread(0));
    expect(upper.insertAt).toBe(at(lower, "#(增)"));
    expect(applied(lower, upper)).toBe("@1\n\n#()#(增)#甲\n乙乙乙乙\n");
  });

  it("格式化把同行重复的 # 并掉之后（#()#()#甲 写作 #()()甲）：两个空的 #() 仍各对着一个圈，不再补", () => {
    const merged = "@1\n\n#()()甲\n乙乙乙乙\n";
    const holes = find(merged, stack, unread(0, 1));
    expect(holes.map((hint) => [hint.stack, hint.done, hint.open, hint.insertAt, hint.caret])).toEqual([
      [0, false, true, at(merged, "#()"), at(merged, "#()") + 2],
      [1, false, true, at(merged, "()甲"), at(merged, "()甲") + 2],
    ]);
    expect(ringTitle(holes[1]!)).toContain("已补上空的 #()");
    // 上圈填上标签：它已录，下圈还是空的 #()
    const filled = merged.replace("#()", "#(十二)");
    expect(find(filled, stack, unread(0, 1)).map((hint) => [hint.done, hint.open === true])).toEqual([[true, false], [false, true]]);
    // 圈注之后、字头之前的空 #() 同理（#(九)#()#甲 → #(九)()甲）
    const after = "@1\n\n#(九)()甲\n乙乙乙乙\n";
    expect(find(after, stack, unread(1)).map((hint) => [hint.done, hint.open === true, hint.insert])).toEqual([[true, false, "#(九)"], [false, true, "#()"]]);
    // 带标签的圈注不会被当成空圈
    expect(find("@1\n\n#()(增)甲\n乙乙乙乙\n", stack, unread(0)).map((hint) => [hint.done, hint.open === true])).toEqual([[false, true], [true, false]]);
  });

  it("空的 #() 补在那里之后标签才读出来（余画查到了）：仍然只把光标放回括号里，不再补一遍", () => {
    const typed = "@1\n\n#()#甲\n乙乙乙乙\n";
    const [open, low] = find(typed, stack);
    expect(open).toMatchObject({ stack: 0, done: false, open: true, insert: "#(九)", insertAt: at(typed, "#()"), caret: at(typed, "#()") + 2 });
    expect(ringTitle(open)).toContain("已补上空的 #()");
    expect(ringTitle(open)).toContain("原图读作「九」");
    expect(applied(typed, low)).toBe("@1\n\n#()#(增)#甲\n乙乙乙乙\n");
  });

  it("旧写法：独占一行、叠在字头上方的空 #() 同样算已补", () => {
    const typed = "@1\n\n#()\n#甲\n乙乙乙乙\n";
    const [open, low] = find(typed, stack, unread(0, 1));
    expect(open).toMatchObject({ stack: 0, open: true, insertAt: at(typed, "#()"), caret: at(typed, "#()") + 2 });
    expect(low.insertAt).toBe(at(typed, "#甲"));
  });

  it("落点在几个字头之间拿不准：数字圈按余画在候选里选，余画等于标签的恰有一个才取它", () => {
    // 原图一个字头槽都没认出来：两个转写字头都丢了，圈跳在哪里都一样贵
    const reference = "@1\n\n#(二)甲\n乙乙\n#丙\n乙乙\n";
    const draft = uncircle(reference);
    const noSlots = (g: ScanGrid) => ({ ...g, large_rows: g.large_rows.map(() => []) });
    const [hint] = pending(draft, reference, noSlots);
    expect(hint).toMatchObject({ certain: false, head: "甲", candidates: ["甲", "丙"] });
    expect(hint).not.toHaveProperty("picked");
    const doc = parseKangxiDocument(draft), ref = parseKangxiDocument(reference);
    const grid = { ...noSlots(gridFor(laid(reference))), rings: ringsFor(ref, layout3(ref)[0]) };
    const at_ = (strokes: HeadStrokes) => resolveRings(doc, layout3(doc)[0], grid, draft, strokes).filter((h) => !h.done)[0];
    const picked = at_({ 甲: { extra_strokes: 5 }, 丙: { extra_strokes: 2 } });
    expect(picked).toMatchObject({ certain: true, picked: "strokes", head: "丙", insert: "#(二)", insertAt: at(draft, "#丙") });
    expect(ringTitle(picked)).toContain("按字头「丙」的余画选定");
    // 两个候选都合得上、都合不上、或者没给余画：不选，照旧补在最靠前的候选处
    expect(at_({ 甲: { extra_strokes: 2 }, 丙: { extra_strokes: 2 } })).toMatchObject({ certain: false, head: "甲", insertAt: at(draft, "#甲") });
    expect(at_({ 甲: { extra_strokes: 8 }, 丙: { extra_strokes: 8 } })).toMatchObject({ certain: false, head: "甲" });
    expect(at_({})).toMatchObject({ certain: false, head: "甲" });
    expect(resolveRings(doc, layout3(doc)[0], grid, draft)[0]).toMatchObject({ certain: false, head: "甲" });
  });

  it("落点拿得准的圈不因余画改落点，拿不准的增圈也不选", () => {
    const edited = uncircle(stack);                           // 字头槽齐全：九 圈的落点拿得准
    const [top] = find(edited, stack, unread(1), { 甲: { extra_strokes: 3 } });
    expect(top).toMatchObject({ certain: true, head: "甲", insertAt: at(edited, "#甲") });
    expect(top).not.toHaveProperty("candidates");
    expect(top).not.toHaveProperty("picked");
    const reference = "@1\n\n#(增)甲\n乙乙\n#丙\n乙乙\n";   // 槽都没认出来：增 圈在两个字头间拿不准
    const [zeng] = find(uncircle(reference), reference, (g) => ({ ...g, large_rows: g.large_rows.map(() => []) }), { 甲: { extra_strokes: 2 }, 丙: { extra_strokes: 2 } });
    expect(zeng).toMatchObject({ certain: false, head: "甲", candidates: ["甲", "丙"] });
    expect(zeng).not.toHaveProperty("picked");
  });

  it("叠圈跨大列：上圈在上一大列末尾、下圈在下一大列开头（字头在那里），仍是一叠", () => {
    const reference = `@1\n\n#甲\n${"乙".repeat(20)}\n${"乙".repeat(20)}\n#(九)\n\n#(增)丁\n戊戊戊戊\n`;
    expect(laid(reference).bands.map((band) => band.rows)).toEqual([24, 6]);
    const draft = reference.replace("#(九)\n", "").replace("#(增)丁", "#丁");
    const [top, low] = pending(draft, reference);
    expect([top.ring.band, top.stack, low.ring.band, low.stack]).toEqual([0, 0, 1, 1]);
    expect(top).toMatchObject({ certain: true, head: "丁", insertAt: at(draft, "#丁") });
    const typed = applied(draft, top);                                  // #(九)#丁
    const [next] = pending(typed, reference);
    expect(next).toMatchObject({ stack: 1, insert: "#(增)" });
    expect(applied(typed, next)).toBe(`@1\n\n#甲\n${"乙".repeat(20)}\n${"乙".repeat(20)}\n\n#(九)#(增)#丁\n戊戊戊戊\n`);
    // 先补下圈：上圈落在下圈之前
    const lower = applied(draft, low);
    const [upper] = pending(lower, reference);
    expect(applied(lower, upper)).toBe(`@1\n\n#甲\n${"乙".repeat(20)}\n${"乙".repeat(20)}\n\n#(九)#(增)#丁\n戊戊戊戊\n`);
  });
});
