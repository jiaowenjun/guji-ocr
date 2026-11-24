import { describe, expect, it } from "vitest";
import fixture from "./fixtures/ocr-support-parity.json";
import {
  findOcrExtra,
  ocrExtraMarks,
  ocrGroups,
  ocrSpans,
  ocrText,
  pageStream,
} from "../src/components/dataset/ocr-support";
import { parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";
import { getPageFrame } from "../src/ir/page-frame";

const chars = (text: string) => [...text];
const pad = (ch: string, n = 20) => ch.repeat(n);

describe("OCR 文本归一（与 tools/dataset/ocr_text.py 同口径）", () => {
  it("空行分组＝物理列，组内换行拼掉；邊題只剔末尾至多 2 个含卷次题签的短组", () => {
    expect(ocrGroups("甲\n乙\n\n丙丁\n\n子集上\n\n康熙字典\n")).toEqual(["甲乙", "丙丁"]);
    // 第三个题签组不剔
    expect(ocrGroups("甲\n\n子集上\n\n丑集中\n\n寅集下")).toEqual(["甲", "子集上"]);
    // 正文里的「康熙字典」不剔：组太长
    expect(ocrGroups("甲\n\n康熙字典者古今韻書之總匯也凡五萬餘字")).toHaveLength(2);
  });

  it("整页缓存：正文不足 20 字、模型不是 paddle 或格式不对时这一路不可用", () => {
    expect(ocrText({ markdown: "甲乙丙" }, null).whole).toBeNull();
    expect(ocrText({ markdown: pad("甲"), model: "other" }, null).whole).toBeNull();
    expect(ocrText({ markdown: 42 }, null).whole).toBeNull();
    expect(ocrText(null, null)).toEqual({ whole: null, columns: null });
    // model 缺省按 paddle；标点与占位符不计入正文
    expect(ocrText({ markdown: `${pad("甲")}\n\n乙，丙。*` }, null).whole).toBe(`${pad("甲")}乙丙`);
    // 书名框的两种写法都不计入：OCR 会把黑框读成 〔〕
    expect(ocrText({ markdown: `${pad("甲")}〔乙〕【丙】` }, null).whole).toBe(`${pad("甲")}乙丙`);
  });

  it("分列缓存：8 列须齐全、每列都有结果；只留汉字与私用区字", () => {
    const column = (markdown: string | null, index: number) => ({ index, x1: 100 * index, x2: 100 * index + 50, markdown });
    const complete = { model: "paddle", columns: [column('<table><tr><td style="text-align: center;">字</td></tr></table> ab 12', 1), ...Array.from({ length: 7 }, (_, i) => column(`第${i}列・韻`, i + 2))] };
    // 拉丁字母、数字、间隔点都不留
    expect(ocrText(null, complete).columns).toBe(`字${"第列韻".repeat(7)}`);
    // 有一列没有结果 → 整份不用
    expect(ocrText(null, { ...complete, columns: complete.columns.map((c, i) => (i === 3 ? { ...c, markdown: null } : c)) }).columns).toBeNull();
    // 不足 8 列、缺 model 都不用
    expect(ocrText(null, { ...complete, columns: complete.columns.slice(1) }).columns).toBeNull();
    expect(ocrText(null, { columns: complete.columns }).columns).toBeNull();
  });

  it("与 Python 参考实现对真实缓存逐页一致（含邊題页、残缺页、无分列缓存的页）", () => {
    for (const page of fixture.ocrText) {
      expect(ocrText(page.whole, page.columns), `@${page.page}`).toEqual({ whole: page.expected.whole, columns: page.expected.columns });
    }
  });
});

describe("转写字符流", () => {
  it("去标点、空白与占位 *，注释不入流；字头、圈注、古文变体都保留", () => {
    const doc = parseKangxiDocument("@1\n\n#(增)甲，古文：𠠁乙\n丙丁。// 註\n戊　己*庚\n");
    const stream = pageStream(doc.pages[0]);
    // 「古文」是占两格的小字标签，照常入流
    expect(stream.map((c) => c.ch).join("")).toBe("增甲古文𠠁乙丙丁戊己庚");
    expect(stream[0].target).toEqual({ kind: "large", elId: doc.pages[0].bands[0].lines[0].elements[0].id });
    expect(stream[4].ch).toBe("𠠁"); // 扩展区字是一个码点，不被拆成两个代理
    expect(stream[4].target.kind).toBe("large");
    expect(stream[6].target.kind).toBe("cell");
  });

  it("与 Python 原型的字符流逐页一致", () => {
    for (const page of fixture.align) {
      expect(pageStream(parseKangxiDocument(page.source).pages[0]).map((c) => c.ch).join(""), `@${page.page}`).toBe(page.stream);
    }
  });
});

describe("对齐与分类", () => {
  const stream = (text: string) => chars(text);

  it("整页 OCR 没有、两侧锚点紧邻；分列 OCR 也没有 → 可疑额外内容", () => {
    const d = stream(`甲${pad("乙", 8)}丁`);
    expect(findOcrExtra(d, { whole: `甲丁${pad("丙")}`, columns: `甲丁${pad("戊")}` })).toEqual([
      { start: 1, end: 9, text: pad("乙", 8), bridge: 0, sources: 2 },
    ]);
    // 没有分列缓存时只凭整页一路
    expect(findOcrExtra(d, { whole: `甲丁${pad("丙")}`, columns: null })).toEqual([
      { start: 1, end: 9, text: pad("乙", 8), bridge: 0, sources: 1 },
    ]);
  });

  it("分列 OCR 里找得到这段字 → 不算（是整页 OCR 漏识）", () => {
    const d = stream(`甲${pad("乙", 8)}丁`);
    expect(findOcrExtra(d, { whole: `甲丁${pad("丙")}`, columns: `甲丁${pad("戊")}${pad("乙", 8)}` })).toEqual([]);
    // 分列 OCR 过短时它「没有」不说明什么，不作旁证
    expect(findOcrExtra(d, { whole: `甲丁${pad("丙")}`, columns: "甲丁戊" })[0].sources).toBe(1);
  });

  it("只是 OCR 阅读序不同 → 不算", () => {
    const d = stream(`${pad("甲", 5)}${pad("乙", 8)}${pad("丁", 8)}${pad("戊", 5)}`);
    const o = stream(`${pad("甲", 5)}${pad("丁", 8)}${pad("乙", 8)}${pad("戊", 5)}`);
    expect(ocrSpans(d, o).map((s) => [s.kind, s.text])).toEqual([["order", pad("丁", 8)]]);
    expect(findOcrExtra(d, { whole: o.join(""), columns: null })).toEqual([]);
  });

  it("同一位置 OCR 另有一大段 → differ，不标", () => {
    const d = stream(`甲${pad("乙", 8)}丁`);
    expect(ocrSpans(d, stream(`甲${pad("丙", 8)}丁`)).map((s) => s.kind)).toEqual(["differ"]);
    expect(findOcrExtra(d, { whole: `甲${pad("丙", 8)}丁${pad("己")}`, columns: null })).toEqual([]);
  });

  it("不足 8 字、贴着页首页尾没有锚点的段都不标", () => {
    expect(ocrSpans(stream(`甲${pad("乙", 7)}丁`), stream("甲丁"))).toEqual([]);
    expect(ocrSpans(stream(`${pad("乙", 8)}丁`), stream("丁")).map((s) => s.kind)).toEqual(["edge"]);
    expect(ocrSpans(stream(`甲${pad("乙", 8)}`), stream("甲")).map((s) => s.kind)).toEqual(["edge"]);
    expect(findOcrExtra(stream(`${pad("乙", 8)}丁`), { whole: "丁", columns: null })).toEqual([]);
  });

  it("常见字的偶然对位不会把一段多余文字切碎", () => {
    const d = stream("甲乙乙又乙乙乙也乙丁");
    expect(findOcrExtra(d, { whole: "甲又也丁", columns: null })).toEqual([
      { start: 1, end: 9, text: "乙乙又乙乙乙也乙", bridge: 2, sources: 1 },
    ]);
  });

  it("整页 OCR 不可用时不标", () => {
    expect(findOcrExtra(stream(`甲${pad("乙", 8)}丁`), { whole: null, columns: "甲丁" })).toEqual([]);
  });

  it("与 Python 参考实现对真实页面逐页一致：分类与最终标出的段", () => {
    for (const page of fixture.align) {
      const d = chars(page.stream);
      const ocr = { whole: page.whole, columns: page.columns };
      expect(ocrSpans(d, chars(page.whole)).map((s) => [s.kind, s.text]), `@${page.page}`).toEqual(page.spans);
      expect(findOcrExtra(d, ocr).map(({ start, end, text, bridge }) => ({ start, end, text, bridge })), `@${page.page}`).toEqual(page.flagged);
    }
  });
});

describe("候选段 → 渲染图字格色块", () => {
  const doc = parseKangxiDocument(`@1\n\n#甲\n${pad("乙", 8)}丁\n`);
  const page = layout3(doc)[0];
  const ocr = { whole: `甲丁${pad("丙")}`, columns: `甲丁${pad("戊")}` };

  it("色块恰好盖住候选段的每个字格；同一小列里连续的格并成一块", () => {
    const marks = ocrExtraMarks(doc, page, ocr);
    const covered = new Set(marks.flatMap((m) => Array.from({ length: m.rowEnd - m.rowStart }, (_, i) => `${m.colStart}:${m.rowStart + i}`)));
    const { colOffset } = getPageFrame(page);
    const wanted = new Set<string>();
    page.bands.forEach((band, bi) => band.items.forEach((item) => {
      if (item.kind !== "run") return;
      item.cells.forEach((ch, i) => { if (ch === "乙") wanted.add(`${page.colStarts[bi] + colOffset + item.c}:${item.r + i}`); });
    }));
    expect([...wanted]).toHaveLength(8);
    expect(covered).toEqual(wanted);
    expect(marks.every((m) => m.colEnd === m.colStart + 1 && m.sources === 2)).toBe(true);
    // 同一列里相邻的格是一块，不是一字一块
    expect(marks.length).toBeLessThan(8);
    expect(marks[0].note).toMatch(/^OCR 无此段（8 字）：乙乙乙乙乙乙乙乙。整页与分列 OCR 都没有/);
  });

  it("OCR 里都有的页、没有 OCR 的页不产生色块", () => {
    expect(ocrExtraMarks(doc, page, { whole: `甲${pad("乙", 8)}丁`, columns: "甲" })).toEqual([]);
    expect(ocrExtraMarks(doc, page, { whole: null, columns: null })).toEqual([]);
  });
});
