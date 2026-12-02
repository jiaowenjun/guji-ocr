// @vitest-environment jsdom
import { act, createElement, createRef } from "react";
import { createRoot } from "react-dom/client";
import { EditorView } from "@codemirror/view";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { findTailHint, findTailHints, parseTailReview, tailCellHint, tailGaps, tailKey, type TailHint } from "../src/components/dataset/tail-hint";
import { compareBlankCells, type ScanGrid } from "../src/components/dataset/scan-grid";
import { hintTitle, type MissingStarHint } from "../src/components/dataset/missing-stars";
import { StarHintedMatrix } from "../src/components/dataset/StarHintedMatrix";
import { MatrixPages } from "../src/components/matrix/MatrixPages";
import { GujiEditor, type GujiEditorHandle } from "../src/components/editor/GujiEditor";
import type { DocChange } from "../src/components/editor/changes";
import { parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3, type L3Page } from "../src/ir/layout3";
import { formatFlow } from "../src/parser/format-flow";
import { gridFor } from "./helpers/scan-grid-fixture";

Object.defineProperties(Range.prototype, {
  getClientRects: { configurable: true, value: () => [] },
  getBoundingClientRect: { configurable: true, value: () => new DOMRect() },
});

const NOTE = "// 页尾待核：OCR 余文「公則可」3 字，库文邻文「公則可衆」，连续匹配锚点不足；请核对末列原图";
const laid = (source: string) => layout3(parseKangxiDocument(source))[0];
/** 最左那条大列：大字之后 44 个小字格（两个小列各 22 格，第 3–24 行），页尾是「公則可」 */
const BING = "丙".repeat(41);
const full = `@1\n\n#甲\n乙乙乙$\n#乙\n${BING}公則可\n`;
/** 转写比原书页尾少三个字，末行留着待核注释 */
const draft = `@1\n\n#甲\n乙乙乙$\n#乙\n${BING}\n${NOTE}\n`;
const page = laid(draft);
/** 原图：与原书（full）一致 */
const scan: ScanGrid = gridFor(laid(full));
const find = (text: string, current: L3Page = laid(text)) => findTailHint(current, compareBlankCells(current, scan), text);
/** 原图取另一份转写（pageTail 比它少了页尾的字） */
const findAgainst = (reference: string, text: string) => findTailHint(laid(text), compareBlankCells(laid(text), gridFor(laid(reference))), text);
/** 左键采用：把提示给的那一段换成提示给的文本 */
const adopt = (text: string, hint: TailHint) => text.slice(0, hint.replaceFrom) + hint.insert + text.slice(hint.replaceTo);
/** 最后一行非空的行 */
const lastLine = (text: string) => text.split("\n").filter((line) => line.trim()).at(-1);
const withNote = (nearby: string) => NOTE.replace("「公則可衆」", `「${nearby}」`);
/** 中间漏了一格（写成占位 *）：格数不变 */
const holed = (text: string) => text.replace(BING, `${"丙".repeat(10)}*${"丙".repeat(30)}`);

const buttons = (root: HTMLElement) => [...root.querySelectorAll<HTMLButtonElement>("[data-cell-hint]")];

describe("页尾待核：读注释", () => {
  it("注释行与邻文的范围；注释行之前最后一个内容记号是小字时，记下新字接的位置", () => {
    const from = draft.indexOf(NOTE), nearbyFrom = from + NOTE.indexOf("公則可衆");
    expect(parseTailReview(draft, 1)).toEqual({
      nearby: "公則可衆", from, to: draft.length - 1, nearbyFrom, nearbyTo: nearbyFrom + 4,
      before: { at: draft.indexOf(`\n${NOTE}`), small: true }, after: null,
    });
  });

  it("接的位置只认内容记号：行尾的 $、注释、空行不算；大字和圈注后面要另起一行；页码行不算", () => {
    const before = (text: string) => parseTailReview(text, 1)!.before;
    expect(before(`@1\n${NOTE}\n`)).toBeNull();
    expect(before(`@1\n\n#乙\n${NOTE}\n`)).toEqual({ at: 6, small: false });
    expect(before(`@1\n\n#(十二)(增)\n${NOTE}\n`)).toEqual({ at: 12, small: false });
    expect(before(`@1\n\n乙乙$\n${NOTE}\n`)).toEqual({ at: 6, small: true });
    expect(before(`@1\n\n乙乙 // 小注\n${NOTE}\n`)).toEqual({ at: 6, small: true });
    // 隔着空行、别的注释：还是接在最后一个字的后面
    expect(before(`@1\n\n乙乙\n\n//：又乙\n\n${NOTE}\n`)).toEqual({ at: 6, small: true });
    // CRLF：位置在 \r 之前
    const crlf = "@1\r\n\r\n乙乙\r\n// 页尾待核：OCR 余文「丁」1 字，库文邻文「丁戊」，连续匹配锚点不足；请核对末列原图\r\n";
    expect(parseTailReview(crlf, 1)).toMatchObject({ before: { at: 8, small: true }, from: 10, to: crlf.length - 2 });
  });

  it("书名号的括号也算内容：页尾以闭括号收尾时接在闭括号之后，不进书名号（@1103「【正⏎韻】」）", () => {
    const before = (text: string) => parseTailReview(text, 1)!.before;
    // 接在 】 之后（原来停在「韻」之后，补的字成了「韻公】」）
    expect(before(`@1\n\n#乙\n【正\n韻】\n${NOTE}\n`)).toEqual({ at: 12, small: true });
    // 闭括号独占一行：接在它后面、同一行
    expect(before(`@1\n\n#乙\n【正\n】\n${NOTE}\n`)).toEqual({ at: 11, small: true });
    // 闭括号后面的 $ 留在行尾
    expect(before(`@1\n\n#乙\n【正\n韻】$\n${NOTE}\n`)).toEqual({ at: 12, small: true });
    // 行尾是没闭合的开括号：排在它后面（新字是那个书名的第一字）
    expect(before(`@1\n\n#乙\n又【\n${NOTE}\n`)).toEqual({ at: 9, small: true });
    // 括号跟着前面的字走：大字后面的括号之后照样另起一行
    expect(before(`@1\n\n#乙】\n${NOTE}\n`)).toEqual({ at: 7, small: false });
  });

  it("邻文是「（无）」、没有邻文、不是本页的，都不算", () => {
    expect(parseTailReview(draft.replace("「公則可衆」", "「（无）」"), 1)).toBeNull();
    expect(parseTailReview(draft.replace("，库文邻文「公則可衆」", ""), 1)).toBeNull();
    // 缓冲里有多页：注释在别的页
    expect(parseTailReview(`@1\n\n#甲\n乙乙\n\n@2\n\n#乙\n${NOTE}\n`, 1)).toBeNull();
    expect(parseTailReview(`@2\n\n#乙\n${NOTE}\n`, 1)).toBeNull();
    // 本页有注释，后面还有别的页：照常取本页的，接的位置不跨页
    expect(parseTailReview(`${draft}@2\n\n#乙\n丙丙\n`, 1)).toMatchObject({ nearby: "公則可衆", from: draft.indexOf(NOTE) });
    expect(parseTailReview(`@1\n\n#甲\n乙乙\n\n@2\n${NOTE}\n`, 2)).toMatchObject({ before: null });
  });

  it("有多行待核注释时以最后一行为准", () => {
    const two = `${draft}// 页尾待核：OCR 余文「同」1 字，库文邻文「虱」，连续匹配锚点不足；请核对末列原图\n`;
    expect(parseTailReview(two, 1)).toMatchObject({ nearby: "虱", from: draft.length });
  });

  it("注释行之后本页还有非空的行：记下最后一行的末尾和最后一个内容记号；空行不算，别的页不算", () => {
    const after = (tail: string) => parseTailReview(`${draft}${tail}`, 1)!.after;
    expect(after("\n\n")).toBeNull();
    const slot = `${draft}#(十二)(增)\n`;
    expect(parseTailReview(slot, 1)!.after).toEqual({ end: slot.length - 1, anchor: { at: slot.length - 1, small: false } });
    const typed = `${draft}公\n`;
    expect(parseTailReview(typed, 1)!.after).toEqual({ end: typed.length - 1, anchor: { at: typed.length - 1, small: true } });
    expect(parseTailReview(`${typed}\n\n`, 1)!.after).toMatchObject({ end: typed.length - 1 });
    expect(parseTailReview(`${typed}//：又公\n`, 1)!.after).toEqual({ end: typed.length + 5, anchor: { at: typed.length - 1, small: true } });
    // 后面只有注释行：没有可接的内容
    expect(parseTailReview(`${draft}//：又公\n`, 1)!.after).toEqual({ end: draft.length + 5, anchor: null });
    expect(parseTailReview(`${typed}@2\n\n#乙\n丙\n`, 1)!.after).toMatchObject({ end: typed.length - 1 });
  });
});

describe("页尾待核：页尾不匹配的空格", () => {
  it("最左大列里排在最后一个字之后、原图有墨的格子，按阅读序", () => {
    // 转写 41 格均分 21＋20：右小列排到第 23 行、左小列到第 22 行；左小列最下两格原图有墨
    expect(tailGaps(page, compareBlankCells(page, scan))).toEqual([{ band: 1, col: 0, row: 22 }, { band: 1, col: 0, row: 23 }]);
    // 空格对照还没有结果（原图网格没回来、或不是这个版式）
    expect(tailGaps(page, [])).toEqual([]);
  });

  it("最后一个字之前漏的格（中间的红格）不算页尾；别的大列的红格也不算", () => {
    const holedDraft = holed(draft);
    const compared = compareBlankCells(laid(holedDraft), scan);
    // 红格：左小列第 23、24 行（页尾），右小列第 13 行（中间漏的）和第 24 行（阅读序上排在左小列的字之前）
    expect(compared.filter((c) => !c.match).map(({ col, row }) => `${col}:${row}`)).toEqual(["12:22", "12:23", "13:12", "13:23"]);
    expect(tailGaps(laid(holedDraft), compared)).toEqual([{ band: 1, col: 0, row: 22 }, { band: 1, col: 0, row: 23 }]);
  });

  it("左小列没排字时，右小列下面的格子也算页尾；页尾从最后一个大字之下算起", () => {
    const short = laid("@1\n\n#甲\n乙乙乙$\n#乙\n丙\n");
    const gaps = tailGaps(short, compareBlankCells(short, scan));
    expect(gaps).toHaveLength(43);
    expect([gaps[0], gaps[19], gaps[20], gaps[21], gaps.at(-1)]).toEqual([
      { band: 1, col: 1, row: 3 }, { band: 1, col: 1, row: 22 }, { band: 1, col: 1, row: 23 }, { band: 1, col: 0, row: 2 }, { band: 1, col: 0, row: 23 },
    ]);
  });

  it("页尾的占位 * 不算有字：原图那里有墨就是红格", () => {
    const starred = laid(draft.replace(BING, `${"丙".repeat(40)}*`));
    expect(tailGaps(starred, compareBlankCells(starred, scan))).toEqual([
      { band: 1, col: 0, row: 21 }, { band: 1, col: 0, row: 22 }, { band: 1, col: 0, row: 23 },
    ]);
  });
});

describe("页尾待核：候选字提示", () => {
  const hint = find(draft)!;

  it("页尾有红格：第一处红格上画邻文的第一字；改动是接在注释行前一行的小字后面，注释里只动邻文", () => {
    expect(hint).toMatchObject({ char: "公", nearby: "公則可衆", cell: { band: 1, col: 0, row: 22 } });
    const from = draft.indexOf(`\n${NOTE}`), nearbyFrom = draft.indexOf("「公則可衆」") + 1;
    expect([hint.replaceFrom, hint.replaceTo, hint.caret]).toEqual([from, nearbyFrom + 4, 1]);
    expect(hint.insert).toBe(`公${draft.slice(from, nearbyFrom)}則可衆`);
    expect(hint.title).toBe("页尾待核：原图此格有墨，转写缺字——库文邻文「公則可衆」的第 1 字「公」（右起第2大列 · 左小列 · 第23行）—— 左键补到页尾，右键删除提示");
    expect(tailKey(hint.cell)).toBe("tail:1:0:22");
  });

  it("左键采用：字排在注释行前面、落在那处红格上，注释行还是本页最后一行，邻文去掉这个字；连着点依次取第 2、3 字，补完写作「（无）」", () => {
    const once = adopt(draft, hint);
    expect(once).toBe(`@1\n\n#甲\n乙乙乙$\n#乙\n${BING}公\n${withNote("則可衆")}\n`);
    // 42 格均分 21＋21：「公」正在提示所画的那一格（左小列第 23 行）
    const left = laid(once).bands[1].items.find((it) => it.kind === "run" && it.c === 0);
    if (left?.kind !== "run") throw new Error("左小列没有小字条目");
    expect([left.r + left.cells.length - 1, left.cells.at(-1)]).toEqual([22, "公"]);
    const second = find(once)!;
    expect(second).toMatchObject({ char: "則", cell: { band: 1, col: 0, row: 23 } });
    expect(adopt(once, second)).toBe(`@1\n\n#甲\n乙乙乙$\n#乙\n${BING}公則\n${withNote("可衆")}\n`);
    const twice = adopt(once, second);
    const third = find(twice)!;
    expect(third).toMatchObject({ char: "可", cell: { band: 1, col: 0, row: 23 } });
    const done = adopt(twice, third);
    // 页尾补齐之后邻文还剩一个字：没有红格就不再提示
    expect(lastLine(done)).toBe(withNote("衆"));
    expect(find(done)).toBeNull();
    // 邻文补完写作「（无）」，之后也不再提示
    const three = draft.replace("「公則可衆」", "「公則可」");
    let text = three;
    for (const expected of ["公", "則", "可"]) {
      const next = find(text)!;
      expect(next.char).toBe(expected);
      text = adopt(text, next);
    }
    expect(lastLine(text)).toBe(withNote("（无）"));
    expect(find(text)).toBeNull();
  });

  it("一次改动就是一步撤销：范围之外一个字符不动", () => {
    const once = adopt(draft, hint);
    expect(hint.replaceFrom).toBeLessThan(hint.replaceTo);
    expect(once.slice(0, hint.replaceFrom)).toBe(draft.slice(0, hint.replaceFrom));
    expect(once.slice(hint.replaceFrom + hint.insert.length)).toBe(draft.slice(hint.replaceTo));
  });

  it("格式化之后注释行还在最后，接着取下一个字", () => {
    const once = formatFlow(adopt(draft, hint));
    expect(once.trimEnd().endsWith(`公\n${withNote("則可衆")}`)).toBe(true);
    expect(find(once)).toMatchObject({ char: "則" });
  });

  it("注释行之前接不上小字（大字、圈注），或隔着空行、别的注释：字紧贴那个记号，接不上的另起一行", () => {
    const head = "@1\n\n#甲\n乙乙乙$\n#乙\n";
    // 页尾只剩一个字头：原图在它下面还有字。字头后面接不上，字另起一行
    const bare = `${head}${NOTE}\n`;
    const afterHead = findAgainst(`${head}丙\n`, bare)!;
    expect(afterHead).toMatchObject({ char: "公", cell: { band: 1, col: 1, row: 2 } });
    expect(adopt(bare, afterHead)).toBe(`${head}公\n${withNote("則可衆")}\n`);
    // 字头带圈注
    const slotOnly = `@1\n\n#甲\n乙乙乙$\n#(十二)(增)乙\n${withNote("公則可衆")}\n`;
    expect(adopt(slotOnly, findAgainst(`@1\n\n#甲\n乙乙乙$\n#(十二)(增)乙\n丙\n`, slotOnly)!)).toBe(`@1\n\n#甲\n乙乙乙$\n#(十二)(增)乙\n公\n${withNote("則可衆")}\n`);
    // 隔着空行：接在空行前面那一行的小字后面，不另起一个大列
    const gapped = `${head}丙\n\n${NOTE}\n`;
    expect(adopt(gapped, findAgainst(`${head}丙丁\n`, gapped)!)).toBe(`${head}丙公\n\n${withNote("則可衆")}\n`);
    // 隔着别的注释
    const commented = `${head}丙\n//：又丙\n${NOTE}\n`;
    expect(adopt(commented, findAgainst(`${head}丙丁\n`, commented)!)).toBe(`${head}丙公\n//：又丙\n${withNote("則可衆")}\n`);
    // 行尾有 $ 和注释：留在新字之后
    const ruled = `${head.replace("乙乙乙$\n", "乙乙乙$ // 断\n")}丙\n${NOTE}\n`;
    expect(adopt(ruled, findAgainst(`${head}丙丁\n`, ruled)!)).toBe(`@1\n\n#甲\n乙乙乙$ // 断\n#乙\n丙公\n${withNote("則可衆")}\n`);
  });

  it("注释行后面本来就有内容：新字接在页尾，注释行移到本页最后一行", () => {
    // 页尾是用户手补的一个字头槽，原图在它下面还有字
    const slotted = `@1\n\n#甲\n乙乙乙$\n#乙\n${BING}\n${NOTE}\n#(十二)(增)\n`;
    const reference = `@1\n\n#甲\n乙乙乙$\n#乙\n${BING}公則可\n#(十二)(增)\n丁\n`;
    const hint2 = findAgainst(reference, slotted)!;
    // 「十二」「增」两个圈注上下各占一格：字头槽占满第 1–4 行，原图在它下面第 5 行有字
    expect(hint2).toMatchObject({ char: "公", cell: { band: 2, col: 1, row: 4 }, replaceFrom: slotted.indexOf(NOTE), replaceTo: slotted.length - 1 });
    expect(adopt(slotted, hint2)).toBe(`@1\n\n#甲\n乙乙乙$\n#乙\n${BING}\n#(十二)(增)\n公\n${withNote("則可衆")}\n`);
    // 后面是以小字收尾的内容：直接接上，光标落在新字之后
    const typed = `${draft}丁\n`;
    const hint3 = find(typed)!;
    expect([hint3.char, hint3.caret]).toEqual(["公", 2]);
    expect(adopt(typed, hint3)).toBe(`@1\n\n#甲\n乙乙乙$\n#乙\n${BING}\n丁公\n${withNote("則可衆")}\n`);
    // 后面只有注释行：字还是排在注释行前面，注释行挪到那行注释之后
    const commented = `${draft}//：又公\n`;
    expect(adopt(commented, find(commented)!)).toBe(`@1\n\n#甲\n乙乙乙$\n#乙\n${BING}公\n//：又公\n${withNote("則可衆")}\n`);
    // 注释行是本页第一行、后面只有一个字头：原图在字头下面有字。字接不上大字，另起一行；注释行挪到最后
    const first = `@1\n${withNote("公")}\n#乙\n`;
    const hint4 = findAgainst("@1\n\n#乙\n丙\n", first)!;
    expect([hint4.replaceFrom, hint4.caret]).toEqual([3, "#乙\n公".length]);
    expect(adopt(first, hint4)).toBe(`@1\n#乙\n公\n${withNote("（无）")}\n`);
  });

  it("页尾以书名号收尾（@1103）：字排在闭括号之后，不进书名号；闭括号独占一行时接在同一行；注释行后面有内容时也一样", () => {
    const head = "@1\n\n#甲\n乙乙乙$\n#乙\n";
    // 41 个丙加「集韻」共 43 字，均分 22＋21；原图在页尾多一个字
    const closed = `${head}${BING}【集韻】\n${withNote("公則可衆")}\n`;
    const closedHint = findAgainst(`${head}${BING}【集韻】公\n`, closed)!;
    expect(closedHint).toMatchObject({ char: "公", caret: 1 });
    expect(closedHint.replaceFrom).toBe(closed.indexOf("【集韻】") + "【集韻】".length);
    const once = adopt(closed, closedHint);
    expect(once).toBe(`${head}${BING}【集韻】公\n${withNote("則可衆")}\n`);
    expect(once).not.toContain("公】");
    // 闭括号独占一行（40 个丙加「集」共 41 字，均分 21＋20；原图左小列第 22 行多一个字）
    const orphan = `${head}${"丙".repeat(40)}【集\n】\n${withNote("公則可衆")}\n`;
    expect(adopt(orphan, findAgainst(`${head}${"丙".repeat(40)}【集\n】公\n`, orphan)!))
      .toBe(`${head}${"丙".repeat(40)}【集\n】公\n${withNote("則可衆")}\n`);
    // 注释行后面有内容、以闭括号收尾：新字接在闭括号之后，注释行挪到最后
    const typed = `${draft}【丁】\n`;
    const typedHint = find(typed)!;
    expect([typedHint.char, typedHint.caret]).toEqual(["公", "【丁】公".length]); // 光标落在新字之后
    expect(adopt(typed, typedHint)).toBe(`@1\n\n#甲\n乙乙乙$\n#乙\n${BING}\n【丁】公\n${withNote("則可衆")}\n`);
  });

  it("邻文用完、下一字是新字头、没有可取的字：不提示", () => {
    for (const nearby of ["#公則可", "（无）"]) expect(find(draft.replace("「公則可衆」", `「${nearby}」`))).toBeNull();
  });

  it("没有待核注释、页尾没有红格、空格对照还没出来：不提示", () => {
    expect(find(draft.replace(`${NOTE}\n`, ""))).toBeNull();
    // 转写与原书页尾一致（页尾两侧都空）
    expect(find(`${full}${NOTE}\n`)).toBeNull();
    // 红格不在页尾（中间漏字）
    expect(find(holed(full))).toBeNull();
    expect(findTailHint(page, undefined, draft)).toBeNull();
  });
});

describe("页尾待核：一次补多字", () => {
  const findAll = (text: string, current: L3Page = laid(text)) => findTailHints(current, compareBlankCells(current, scan), text);

  it("每处页尾红格一个候选字：第 k 格画邻文第 k 字，左键补上前 k 字；第一格与 findTailHint 相同", () => {
    const hints = findAll(draft);
    expect(hints.map((h) => [h.char, h.fill, h.cell.row])).toEqual([["公", "公", 22], ["則", "公則", 23]]);
    expect(hints[0]).toEqual(find(draft));
    expect(hints.map((h) => tailKey(h.cell))).toEqual(["tail:1:0:22", "tail:1:0:23"]);
    // 点第二格：一次补上「公則」，注释里的邻文剩下「可衆」；一步改动
    const both = adopt(draft, hints[1]);
    expect(both).toBe(`@1\n\n#甲\n乙乙乙$\n#乙\n${BING}公則\n${withNote("可衆")}\n`);
    expect(both).toBe(adopt(adopt(draft, hints[0]), find(adopt(draft, hints[0]))!));
    expect(hints[1].caret).toBe(2);
    expect(hints[1].title).toBe("页尾待核：原图此格有墨，转写缺字——库文邻文「公則可衆」的第 2 字「則」（右起第2大列 · 左小列 · 第24行）—— 左键把前 2 字「公則」一次补到页尾，右键删除提示");
    // 补完之后接着按剩下的红格给
    expect(findAll(both).map((h) => h.fill)).toEqual(["可"]);
  });

  it("画到红格用完、邻文用完或遇到新字头为止", () => {
    // 邻文只剩一个字：只有第一格
    expect(findAll(draft.replace("「公則可衆」", "「公」")).map((h) => h.fill)).toEqual(["公"]);
    // 第二字是新字头：只给它之前的；补上之后注释里的邻文从 # 起
    const headed = draft.replace("「公則可衆」", "「公#則可」");
    const [only, ...more] = findAll(headed);
    expect([only.fill, more]).toEqual(["公", []]);
    expect(lastLine(adopt(headed, only))).toBe(withNote("#則可"));
    // 补完写作「（无）」
    const two = draft.replace("「公則可衆」", "「公則」");
    expect(lastLine(adopt(two, findAll(two)[1]))).toBe(withNote("（无）"));
  });

  it("邻文里有 BMP 之外的字（𠀤）：按字切，不切断代理对", () => {
    const wide = draft.replace("「公則可衆」", "「𠀤音灣說」");
    const hints = findAll(wide);
    expect(hints.map((h) => h.fill)).toEqual(["𠀤", "𠀤音"]);
    const both = adopt(wide, hints[1]);
    expect(both).toBe(`@1\n\n#甲\n乙乙乙$\n#乙\n${BING}𠀤音\n${withNote("灣說")}\n`);
    expect(hints[1].caret).toBe("𠀤音".length);
  });
});

describe("页尾待核：渲染图上的格", () => {
  const hint = find(draft)!;

  it("大列内坐标换算成版框小格（正文靠右对齐）；越出版框的不画", () => {
    // 两条大列共 4 小列，版框 16 列：最左大列的左小列是第 12 列
    expect(page.colStarts).toEqual([2, 0]);
    expect(tailCellHint(page, hint)).toEqual({
      key: "tail:1:0:22", title: hint.title, char: "公", colStart: 12, colEnd: 13, rowStart: 22, rowEnd: 23,
    });
    expect(tailCellHint(page, { ...hint, cell: { band: 1, col: 0, row: 24 } })).toBeNull();
    expect(tailCellHint(page, { ...hint, cell: { band: 5, col: 0, row: 2 } })).toBeNull();
  });
});

describe("渲染图的页尾候选字", () => {
  let container: HTMLDivElement;
  let root: ReturnType<typeof createRoot>;
  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
  });
  afterEach(async () => {
    await act(async () => root.unmount());
    container.remove();
    vi.unstubAllGlobals();
  });
  const hint = find(draft)!;

  it("MatrixPages：字画在标记里，多一圈 m-cell-hint-char；说明照搬", async () => {
    const cell = tailCellHint(page, hint)!;
    await act(async () => root.render(createElement(MatrixPages, {
      pages: [page], overlays: [], rules: false, cellHints: new Map([[page, [cell]]]),
    })));
    const [button] = buttons(container);
    expect(button.textContent).toBe("公");
    expect([button.className, button.dataset.cellHint, button.dataset.cellHintChar, button.dataset.cellHintKey]).toEqual([
      "m-cell-hint m-cell-hint-char", "certain", "", "tail:1:0:22",
    ]);
    expect([button.style.gridColumn, button.style.gridRow, button.title]).toEqual(["13 / 14", "23 / 24", hint.title]);
    expect(button.querySelector(".m-ring-hint")).toBeNull();
  });

  it("StarHintedMatrix：左键把提示交给 onTailHint，右键交给 onTailDismiss；与缺 * 提示各走各的", async () => {
    const onTailHint = vi.fn(), onTailDismiss = vi.fn(), onStarHint = vi.fn(), onStarDismiss = vi.fn();
    const star: MissingStarHint = {
      insertAt: draft.indexOf("乙"), certain: true, rangeEnd: draft.indexOf("乙"), count: 1, scan: { band: 0, col: 1, row: 2 }, cell: { band: 0, col: 1, row: 2 },
    };
    const once = adopt(draft, hint);
    const next = find(once);
    await act(async () => root.render(createElement(StarHintedMatrix, {
      pages: [laid(once)], overlays: [], rules: false, tailHints: next ? [next] : [], onTailHint, onTailDismiss,
      starHints: [star], onStarHint, onStarDismiss,
      // 缺 * 的格由调用方按它排的版式给（这页没把 * 补进去排，格就按落点字格写死）
      starCells: [{ key: "0:1:2", title: hintTitle(star), star: 1, colStart: 15, colEnd: 16, rowStart: 2, rowEnd: 3 }],
    })));
    const [a, b] = buttons(container);
    expect([a.dataset.cellHintKey, a.textContent, b.dataset.cellHintKey, b.textContent]).toEqual(["0:1:2", "*", "tail:1:0:23", "則"]);
    await act(async () => b.click());
    expect(onTailHint.mock.calls).toEqual([[next]]);
    expect(onStarHint).not.toHaveBeenCalled();
    await act(async () => b.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2 })));
    expect(onTailDismiss.mock.calls).toEqual([[next]]);
    expect(onStarDismiss).not.toHaveBeenCalled();
    expect(onTailHint).toHaveBeenCalledTimes(1);
    await act(async () => a.click());
    expect(onStarHint.mock.calls).toEqual([[star]]);
    expect(a.title).toBe(hintTitle(star));
    // 没有候选字时渲染图上没有它的标记
    await act(async () => root.render(createElement(StarHintedMatrix, {
      pages: [page], overlays: [], rules: false, starHints: [], starCells: [], onStarHint, onStarDismiss, tailHints: [],
    })));
    expect(buttons(container)).toEqual([]);
  });

  it("编辑器：按提示替换那一段，字排在注释行前面、光标落在新字之后；报给宿主的是一步改动（事件 input.hint）", async () => {
    const editor = createRef<GujiEditorHandle>();
    const onChange = vi.fn(), onDocChange = vi.fn();
    await act(async () => root.render(createElement(GujiEditor, { ref: editor, value: draft, onChange, onDocChange })));
    await act(async () => editor.current!.insertText(hint.replaceFrom, hint.insert, undefined, { to: hint.replaceTo, caret: hint.caret }));
    expect(onChange.mock.lastCall?.[0]).toBe(adopt(draft, hint));
    const view = EditorView.findFromDOM(container.querySelector(".cm-content")!)!;
    expect(view.state.selection.main.anchor).toBe(hint.replaceFrom + hint.caret);
    const [[changes]] = onDocChange.mock.calls as unknown as Array<[DocChange[]]>;
    expect(changes).toHaveLength(1);
    expect(changes[0]).toMatchObject({ event: "input.hint", ops: [{ from: hint.replaceFrom, to: hint.replaceTo, insert: hint.insert }] });
    // 撤销一步回到原样（一次改动）
    await act(async () => view.contentDOM.dispatchEvent(
      new KeyboardEvent("keydown", { key: "z", ctrlKey: true, bubbles: true, cancelable: true }),
    ));
    expect(view.state.doc.toString()).toBe(draft);
    expect((onDocChange.mock.calls as unknown as Array<[DocChange[]]>).at(-1)?.[0][0].event).toBe("undo");
  });

  it("编辑器：页尾以书名号收尾（@1103），补的字排在闭括号之后；撤销一步还原", async () => {
    const closed = `@1\n\n#甲\n乙乙乙$\n#乙\n${BING}【集韻】\n${NOTE}\n`;
    const closedHint = findAgainst(`@1\n\n#甲\n乙乙乙$\n#乙\n${BING}【集韻】公\n`, closed)!;
    const editor = createRef<GujiEditorHandle>();
    const onChange = vi.fn(), onDocChange = vi.fn();
    await act(async () => root.render(createElement(GujiEditor, { ref: editor, value: closed, onChange, onDocChange })));
    await act(async () => editor.current!.insertText(closedHint.replaceFrom, closedHint.insert, undefined, { to: closedHint.replaceTo, caret: closedHint.caret }));
    const once = onChange.mock.lastCall?.[0] as string;
    expect(once.slice(once.indexOf("【集韻】"), once.indexOf("【集韻】") + "【集韻】公\n".length)).toBe("【集韻】公\n");
    expect(once).not.toContain("公】");
    expect(once.endsWith(`${withNote("則可衆")}\n`)).toBe(true);
    const view = EditorView.findFromDOM(container.querySelector(".cm-content")!)!;
    expect(view.state.selection.main.anchor).toBe(closedHint.replaceFrom + 1);
    const [[changes]] = onDocChange.mock.calls as unknown as Array<[DocChange[]]>;
    expect(changes).toHaveLength(1);
    expect(changes[0]).toMatchObject({ event: "input.hint", ops: [{ from: closedHint.replaceFrom, to: closedHint.replaceTo, insert: closedHint.insert }] });
    await act(async () => view.contentDOM.dispatchEvent(
      new KeyboardEvent("keydown", { key: "z", ctrlKey: true, bubbles: true, cancelable: true }),
    ));
    expect(view.state.doc.toString()).toBe(closed);
  });
});
