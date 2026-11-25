import { describe, expect, it } from "vitest";
import { findMissingStars } from "../src/components/dataset/missing-stars";
import type { ScanGrid } from "../src/components/dataset/scan-grid";
import { parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";
import { gridFor } from "./helpers/scan-grid-fixture";

const laid = (source: string) => layout3(parseKangxiDocument(source))[0];

/** 用 reference 的原图网格去检查 current 这份转写 */
const find = (current: string, reference = current, ink: Array<[number, number, number]> = [], tweak: (grid: ScanGrid) => ScanGrid = (g) => g) => {
  const doc = parseKangxiDocument(current);
  return findMissingStars(doc, layout3(doc)[0], tweak(gridFor(laid(reference), ink)), current);
};
const at = (source: string, needle: string, from = 0) => source.indexOf(needle, from);

// 一条大列：字头 + 12 小格（右 6 左 6），两处分隔圈各在两小列的第 4 格。
const one = "@1\n\n#甲\n乙乙乙*又乙乙乙*又乙乙乙\n";
// 两个字头：圈分别在字头前一段的右小列、字头后一段的右小列。
const two = "@1\n\n#甲\n乙乙乙*又乙乙乙\n#乙\n丙丙丙*又丙丙丙\n";

describe("原图空格 → 转写缺 * 的提示", () => {
  it("两侧一致时没有提示", () => {
    expect(find(one)).toEqual([]);
    expect(find(two)).toEqual([]);
  });

  it("删去一个 *：恰在该处给出确定的提示，指向原图那个空格", () => {
    const edited = one.replace("乙*又", "乙又");
    const hints = find(edited, one);
    expect(hints).toHaveLength(1);
    expect(hints[0]).toMatchObject({ certain: true, count: 1, insertAt: at(edited, "又"), rangeEnd: at(edited, "又") });
    expect(hints[0].scan).toEqual({ band: 0, col: 1, row: 5 });
    // 渲染页上「又」顶替了原图空格的位置：* 应插在它之前
    expect(hints[0].cell).toEqual({ band: 0, col: 1, row: 5 });
  });

  it("落点字格按渲染页计，可以和原图空格差开：多一个字时差一行；跨小列、跨大列时列号大列号随之", () => {
    const extra = one.replace("乙*又", "乙乙又");
    const [shifted, ...none] = find(extra, one);
    expect(none).toEqual([]);
    expect(shifted.scan).toEqual({ band: 0, col: 1, row: 5 });
    expect(shifted.cell).toEqual({ band: 0, col: 1, row: 6 });

    // 均式排版：11 格分 6＋5，圈在左小列第 1 格；漏掉后 10 格分 5＋5，「又」落到左小列第 2 格
    const left = "@1\n\n#甲\n乙乙乙乙乙乙*又乙乙乙\n";
    const [onLeft, ...noMore] = find(left.replace("*", ""), left);
    expect(noMore).toEqual([]);
    expect(onLeft).toMatchObject({ certain: true, scan: { band: 0, col: 0, row: 2 }, cell: { band: 0, col: 0, row: 3 } });

    // $ 强制换列：第一大列尾部的文字与第二大列开头的文字同属一段，圈落在第二大列
    const flow = "@1\n\n#甲\n乙乙乙乙$\n*又乙乙\n#乙\n丙\n";
    const [next, ...rest] = find(flow.replace("*", ""), flow);
    expect(rest).toEqual([]);
    expect(next).toMatchObject({ certain: true, count: 1, scan: { band: 1, col: 1, row: 0 }, cell: { band: 1, col: 1, row: 0 } });
  });

  it("两个字头各段各缺一处，字头因缺格下移一行仍各自落对", () => {
    const edited = two.replaceAll("*", "");
    const hints = find(edited, two);
    expect(hints.map((h) => h.insertAt)).toEqual([at(edited, "又"), at(edited, "又", at(edited, "又") + 1)]);
    expect(hints.every((h) => h.certain)).toBe(true);
    expect(hints.map((h) => h.scan)).toEqual([{ band: 0, col: 1, row: 5 }, { band: 0, col: 1, row: 11 }]);
  });

  it("转写漏了一个字（原图多一格有墨）不产生提示", () => {
    const edited = one.replace("又乙乙乙*又", "又乙乙*又");
    expect(edited).not.toBe(one);
    expect(find(edited, one)).toEqual([]);
  });

  it("字头前的留白、原图锚点多划进的一行、大列底部的未排字区都不是提示", () => {
    // 原图把字头下方一行也划进了锚点（模型没有）：落在这行的文字格是孤儿格，对到下一行的原图格上。
    const taller = find(two, two, [], (g) => ({ ...g, large_rows: g.large_rows!.map((rows, band) => band === 0 ? [...rows.slice(0, 2), 6, 7, 8] : rows) }));
    expect(taller).toEqual([]);
    // 未排字区：两小列同空的连续区块整块剔除；夹着没报空的行时剩下的空格都在文字之后。
    const fill = (rows: number[], cells: ScanGrid["blank_cells"]) => ({
      ...gridFor(laid(two)), blank_cells: [...cells, ...rows.flatMap((row) => [{ band: 0, col: 0, row }, { band: 0, col: 1, row }])],
    }) as ScanGrid;
    expect(find(two, two, [], (g) => fill([5], g.blank_cells))).toEqual([]);
    expect(find(two, two, [], (g) => fill([14, 15, 16, 17, 18, 19, 20, 21, 22, 23], g.blank_cells))).toEqual([]);
    expect(find(two, two, [], (g) => fill([12, 14, 20], g.blank_cells))).toEqual([]);
  });

  // 〔 与 【 同为书名框（站点转录的另一种写法，格式化前会出现）
  it.each([["【", "】"], ["〔", "〕"]])("* 落在书名框之外：指向开框之前（%s）", (open, close) => {
    const reference = `@1\n\n#甲\n乙乙乙*${open}玉篇${close}乙乙乙\n`;
    const edited = reference.replace("*", "");
    const hints = find(edited, reference);
    expect(hints).toHaveLength(1);
    expect(hints[0].certain).toBe(true);
    expect(edited[hints[0].insertAt]).toBe(open);
    expect(hints[0].insertAt).toBe(at(edited, open));
  });

  it("圈注落在原图锚点行之外（原图只认出字头本身）不产生假提示", () => {
    const reference = "@1\n\n#甲\n乙*又乙乙\n#(增)乙\n丙*又丙丙\n";
    const edited = reference.replace("乙*又", "乙又");
    const annotation: Array<[number, number, number]> = [[0, 0, 5], [0, 1, 5], [0, 0, 6], [0, 1, 6]];
    const hints = find(edited, reference, annotation, (g) => ({ ...g, large_rows: g.large_rows!.map((rows, band) => band === 0 ? rows.filter((r) => r < 5 || r > 6) : rows) })); // 原图只认出两个大字，没认出圈注「增」
    expect(hints).toHaveLength(1);
    expect(hints[0]).toMatchObject({ certain: true, insertAt: at(edited, "又"), scan: { band: 0, col: 1, row: 3 } });
  });

  it("配不上的大列（原图多检出一组锚点）两侧不出提示，其余大列照常", () => {
    const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙$\n#乙\n丙丙丙*又丙丙丙\n";
    const edited = reference.replaceAll("*", "");
    const hints = find(edited, reference, [], (g) => ({ ...g, large_rows: g.large_rows!.map((rows, band) => band === 0 ? [...rows, 10, 11] : rows) }));
    expect(hints).toHaveLength(1);
    expect(hints[0]).toMatchObject({ certain: true, insertAt: at(edited, "又", at(edited, "又") + 1), scan: { band: 1, col: 1, row: 5 } });
  });

  it("转写多出一个字：仍落在圈的真实位置", () => {
    const edited = one.replace("乙*又", "乙乙又");
    const hints = find(edited, one);
    expect(hints).toHaveLength(1);
    expect(hints[0]).toMatchObject({ certain: true, insertAt: at(edited, "又"), scan: { band: 0, col: 1, row: 5 } });
  });

  it("落点确有歧义时标为不确定并给出区间", () => {
    // 圈被录成「乙乙」：多出的那个字在圈之前还是之后被承认，代价相同，圈的落点就差一格。
    const reference = "@1\n\n#甲\n乙乙*乙乙\n#乙\n丙\n";
    const edited = reference.replace("*", "乙乙");
    const [hint, ...rest] = find(edited, reference);
    expect(rest).toEqual([]);
    expect(hint).toMatchObject({ certain: false, scan: { band: 0, col: 1, row: 4 } });
    expect(hint.rangeEnd).toBeGreaterThan(hint.insertAt);
    expect(edited.slice(hint.insertAt, hint.rangeEnd)).toBe("乙"); // 区间只跨一个字
  });

  it("已有的 * 遇上原图漏检（淡记号没被认出）时，不丢掉它、不让其后的圈错位", () => {
    // 第一处的圈原图没报出来；第二处才是真缺的，且紧贴段尾。
    const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙*又乙乙乙\n";
    const edited = reference.replace("乙乙乙*又乙乙乙*又", "乙乙乙*又乙乙乙又"); // 只删第二个 *
    const grid = gridFor(laid(reference));
    const kept = { ...grid, blank_cells: grid.blank_cells.filter((c) => !(c.band === 0 && c.col === 1 && c.row === 5)) };
    const doc = parseKangxiDocument(edited);
    const hints = findMissingStars(doc, layout3(doc)[0], kept, edited);
    expect(hints).toHaveLength(1);
    expect(hints[0]).toMatchObject({ certain: true, insertAt: at(edited, "又", at(edited, "又") + 1) });
  });

  it("近乎空白的页上版框没对准时（几个字对着一大片空格）不出提示", () => {
    const page = "@1\n\n劮𠄝也\n";
    const stray: Array<[number, number, number]> = [[0, 0, 23], [0, 1, 5], [0, 1, 18]]; // 零星墨迹让空格不成整块
    expect(find(page, page, stray)).toEqual([]);
  });

  it("原图网格缺少锚点行（旧缓存、测试桩）时不产生提示", () => {
    const edited = one.replace("乙*又", "乙又");
    const grid = gridFor(laid(one));
    expect(find(edited, one, [], () => ({ ...grid, large_rows: undefined, centered_rows: undefined }))).toEqual([]);
  });
});
