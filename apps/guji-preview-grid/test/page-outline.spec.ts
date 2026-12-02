// 卷部大纲的整理与查找（page-outline.ts）：按清单范围裁卷、找页所在的卷部、卷界刻度、宽缩略图下面放得下的卷名；
// 大纲读取 hook 对返回形状的核对；缩略图带刻度的画法。
import { describe, expect, it } from "vitest";
import { validOutline } from "../src/components/dataset/use-dataset-outline";
import { drawMinimap } from "../src/components/dataset/page-minimap";
import {
  describePage, fitLabels, jiOf, juanAt, juansOf, juanTicks, locate, partLabel, segmentAt, type OutlineSegment,
} from "../src/components/dataset/page-outline";
import type { PageEntry } from "../src/components/dataset/page-entry";

/** 全书的大纲片段：清单是 @3–@12，范围外（@1、@13）的段也要给，看裁得对不对 */
const segments: OutlineSegment[] = [
  { page: 1, juan: "子集上", radical: "一" },
  { page: 4, juan: "子集上", radical: "丶" },
  { page: 7, juan: "子集中", radical: "人" },
  { page: 10, juan: "子集中", radical: "儿" },
  { page: 13, juan: "補遺 子集", radical: "乙" },
];
/** 清单 @3–@12 */
const pages: PageEntry[] = Array.from({ length: 10 }, (_, k) => ({ page: k + 3, image: "", gj: "", width: 1, height: 1 }));
const positions = new Map(pages.map((p, i) => [p.page, i] as const));

describe("卷部大纲", () => {
  it("页所在的段与卷部：清单从一卷中间开始时，头一段之前的页也算头一段", () => {
    expect(segmentAt(segments, 4)).toEqual(segments[1]);
    expect(segmentAt(segments, 9)).toEqual(segments[2]);
    expect(segmentAt(segments, 13)).toEqual(segments[4]);
    expect(segmentAt(segments, 2)).toEqual(segments[0]); // 在头一段之前
    expect(segmentAt([], 3)).toBeNull();
    expect(locate(segments, 8)).toEqual({ juan: "子集中", radical: "人" });
    expect(locate(null, 8)).toBeNull();
    expect(partLabel({ juan: "卯集中", radical: "心" })).toBe("卯集中 · 心部");
  });

  it("页说明：有大纲接上卷部，没有就只有页码和状态", () => {
    expect(describePage({ page: 5 }, "初校", segments)).toBe("@5 · 初校 · 子集上 · 丶部");
    expect(describePage({ page: 12 }, "草稿", segments)).toBe("@12 · 草稿 · 子集中 · 儿部");
    expect(describePage({ page: 3 }, "初校", null)).toBe("@3 · 初校");
  });

  it("集名：「子集上」是子集，「補遺 亥集」是亥集", () => {
    expect(jiOf("子集上")).toBe("子");
    expect(jiOf("亥集下")).toBe("亥");
    expect(jiOf("補遺 亥集")).toBe("亥");
    expect(jiOf("備考 子集")).toBe("子");
  });

  it("清单范围里的卷：范围外的段不要，跨进范围的段从范围的边上起，每卷到下一卷头一页之前", () => {
    const juans = juansOf(segments, 3, 12);
    expect(juans).toEqual([
      { name: "子集上", first: 3, last: 6, parts: [{ page: 3, juan: "子集上", radical: "一" }, { page: 4, juan: "子集上", radical: "丶" }] },
      { name: "子集中", first: 7, last: 12, parts: [{ page: 7, juan: "子集中", radical: "人" }, { page: 10, juan: "子集中", radical: "儿" }] },
    ]);
    // 范围整段在一卷里：只有一卷，两个部
    expect(juansOf(segments, 8, 9)).toEqual([{ name: "子集中", first: 8, last: 9, parts: [{ page: 8, juan: "子集中", radical: "人" }] }]);
    expect(juansOf([], 3, 12)).toEqual([]);
    expect(juanAt(juans, 5)?.name).toBe("子集上");
    expect(juanAt(juans, 7)?.name).toBe("子集中");
    expect(juanAt(juans, 13)).toBeNull();
  });

  it("卷界刻度：每卷头一页一道，换了集的是大刻度", () => {
    const juans = juansOf(segments, 3, 12);
    expect(juanTicks(juans, positions)).toEqual([{ i: 0, major: true }, { i: 4, major: false }]);
    // 清单从别的集开头：第一道总是大的，同集换卷是小的
    const twoJi = juansOf([...segments.slice(0, 4), { page: 11, juan: "丑集上", radical: "口" }], 3, 12);
    expect(juanTicks(twoJi, positions).map((t) => t.major)).toEqual([true, false, true]);
    expect(juanTicks([], positions)).toEqual([]);
  });

  it("宽缩略图下的卷名：从左到右放得下才标，放不下的只留刻度", () => {
    const wide = fitLabels(juansOf(segments, 3, 12), positions, 336, 10);
    expect(wide).toEqual([{ x: expect.closeTo(18.8, 6), text: "子集上" }, { x: expect.closeTo(153.2, 6), text: "子集中" }]); // (0.5/10)×336＋2、(4.5/10)×336＋2
    // 窄到放不下第二个：只标第一个
    expect(fitLabels(juansOf(segments, 3, 12), positions, 60, 10)).toEqual([{ x: 5, text: "子集上" }]);
    // 两个卷挨得极近（全书 36 卷挤在一条上）：后来的让位
    const tight = fitLabels(juansOf([
      { page: 3, juan: "子集上", radical: "一" }, { page: 4, juan: "子集中", radical: "人" }, { page: 9, juan: "丑集上", radical: "口" },
    ], 3, 12), positions, 120, 10);
    expect(tight.map((l) => l.text)).toEqual(["子集上", "丑集上"]);
    // 伸出右缘的不标：清单末尾才开始的卷
    expect(fitLabels(juansOf([{ page: 3, juan: "子集上", radical: "一" }, { page: 12, juan: "丑集上", radical: "口" }], 3, 12), positions, 120, 10)).toEqual([{ x: 8, text: "子集上" }]);
  });

  it("后端返回的大纲核形状：页码须升序的正整数、卷部是字符串；不对当没有", () => {
    expect(validOutline(segments)).toBe(segments);
    expect(validOutline([])).toBeNull();
    expect(validOutline(null)).toBeNull();
    expect(validOutline([{ page: 0, juan: "a", radical: "b" }])).toBeNull();
    expect(validOutline([{ page: 5, juan: "a", radical: "b" }, { page: 5, juan: "a", radical: "c" }])).toBeNull();
    expect(validOutline([{ page: 5, juan: "a", radical: 1 }])).toBeNull();
    expect(validOutline([{ page: 5, juan: "a" }])).toBeNull();
  });

  it("缩略图的刻度：每卷头一页一道一个设备像素宽的线，换集的深；压在游标下面、贴着设备像素", () => {
    const fills: Array<[string, number, number, number, number]> = [];
    const ctx = {
      fillStyle: "",
      setTransform() {}, clearRect() {}, save() {}, beginPath() {}, roundRect() {}, clip() {}, restore() {},
      fillRect(x: number, y: number, w: number, h: number) { fills.push([this.fillStyle, x, y, w, h]); },
    };
    drawMinimap(ctx as unknown as CanvasRenderingContext2D, 120, 12, 2, [[0, 10, "first"]], 10, 2, [{ i: 0, major: true }, { i: 4, major: false }, { i: 7, major: true }]);
    const ticks = fills.filter(([s]) => s.startsWith("rgba(28"));
    // 第 0 页的刻度就是色带左端，不画；4.5/10×120=54、7.5/10×120=90
    expect(ticks).toEqual([["rgba(28, 25, 23, 0.3)", 54, 0, 0.5, 12], ["rgba(28, 25, 23, 0.62)", 90, 0, 0.5, 12]]);
    // 游标在刻度之后画（压在上面）
    expect(fills.at(-2)?.[0]).toBe("rgba(255, 255, 255, 0.85)");
    // 不给刻度：一道也没有
    fills.length = 0;
    drawMinimap(ctx as unknown as CanvasRenderingContext2D, 120, 12, 2, [[0, 10, "first"]], 10, 2);
    expect(fills.filter(([s]) => s.startsWith("rgba(28"))).toEqual([]);
  });
});
