// 行内归一：紧挨在不占格标点前的 * 挪到标点之后；开书名号前后的 * 落在开书名号前。
// 行尾 * 与 #、$、注释、页界都不越过；版式不变、幂等；全语料格式化之后不再有标点前置或开书名号后的 *。
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { formatStars } from "../src/components/dataset/format-stars";
import { formatDocument } from "../src/components/dataset/format-document";
import { gjSourceLines } from "../src/ir/gj2ir";
import { parseKangxiDocument as gj2ir } from "../src/datasets/kangxi";
import { compileProfile } from "../src/ir/profile";
import { GUJI_PROFILE } from "../src/ir/types";
import { scanInline, type InlineToken } from "../src/parser/inline-tokens";
import { visibleLayout } from "./helpers/visible-layout";

const page = (body: string) => `@1\n\n${body}\n`;
const fmt = (body: string) => formatStars(page(body)).text;
const cleanText = compileProfile(GUJI_PROFILE);

/** 正文小字里位置不对的 *：后面紧跟不占格标点（《》按书名号对待，不算），或紧跟在开书名号之后。行首的 * 不算（见 formatStars） */
function misplacedStars(text: string): string[] {
  const found: string[] = [];
  for (const line of gjSourceLines(text)) {
    const tokens = scanInline(line.text).tokens;
    const raw = (t: InlineToken) => line.text.slice(t.from, t.to);
    const isOpen = (t: InlineToken) => t.kind === "book-open" || raw(t) === "《";
    const isStar = (t: InlineToken) => t.kind === "text" && raw(t) === "*" && t.size === "small";
    const isCell = (t?: InlineToken) => t?.kind === "text" && cleanText(t.text).cells.length > 0;
    for (let i = 0; i < tokens.length; i++) {
      const t = tokens[i], next = tokens[i + 1], prev = tokens[i - 1];
      if (!isStar(t)) continue;
      if (t.from > 0 && next?.kind === "text" && next.from === t.to && cleanText(next.text).cells.length === 0 && !"《》".includes(raw(next))) found.push(line.text);
      else if (prev && prev.to === t.from && isOpen(prev) && (isCell(next) || (isStar(next) && isCell(tokens[i + 2])))) found.push(line.text);
    }
  }
  return found;
}

describe("formatStars 规则", () => {
  it.each([
    ["具也*。又備也", "具也。*又備也"],
    ["具也*。【说文】", "具也。*【说文】"],
    ["具也*。〔说文〕", "具也。*〔说文〕"],
    ["甲*，乙", "甲，*乙"],
    ["甲*；乙", "甲；*乙"],
    ["甲*、乙", "甲、*乙"],
    ["甲*：乙", "甲：*乙"],
    ["甲*・乙", "甲・*乙"],
    ["甲*──乙", "甲──*乙"],
    ["甲*。，乙", "甲。，*乙"],
  ])("紧挨在不占格标点前的 * 挪到标点之后：%s → %s", (source, expected) => {
    expect(fmt(source)).toBe(page(expected));
  });

  it("连排的 *、夹着标点的 * 一起挪，顺序不变", () => {
    expect(fmt("甲**。乙")).toBe(page("甲。**乙"));
    expect(fmt("甲*。*。乙")).toBe(page("甲。。**乙"));
    expect(fmt("甲*。*乙")).toBe(page("甲。**乙"));
    expect(formatStars(page("甲*。*。乙")).count).toBe(2);
    expect(formatStars(page("甲。*乙")).count).toBe(0);
  });

  it("下一个字格前紧挨着开书名号时落在开书名号前；《》同理，* 不挪到《之后", () => {
    expect(fmt("甲*。*《正字通》乙")).toBe(page("甲。**《正字通》乙"));
    expect(fmt("甲*《正字通》乙")).toBe(page("甲*《正字通》乙"));
    expect(fmt("甲*《正字通》。乙")).toBe(page("甲*《正字通》。乙"));
  });

  it("开书名号后紧跟的 * 挪到开书名号前", () => {
    expect(fmt("甲。【*說文】乙")).toBe(page("甲。*【說文】乙"));
    expect(fmt("甲。《*正字通》乙")).toBe(page("甲。*《正字通》乙"));
    expect(fmt("甲。【**說文】乙")).toBe(page("甲。**【說文】乙"));
    // 开书名号后不是字格（空框、又一层标点）不动
    expect(fmt("甲。【*】乙")).toBe(page("甲。【*】乙"));
  });

  it("行尾的 * 不动；*。 在行尾只换位成行尾 *，不跨行", () => {
    expect(fmt("甲乙*\n丙")).toBe(page("甲乙*\n丙"));
    expect(fmt("甲乙*\n\n丙")).toBe(page("甲乙*\n\n丙"));
    expect(fmt("甲*。\n丙")).toBe(page("甲。*\n丙"));
    expect(fmt("甲*。\n\n丙")).toBe(page("甲。*\n\n丙"));
    expect(fmt("甲*。")).toBe(page("甲。*"));
  });

  it("不越过 #、$、注释、闭书名号与圈注", () => {
    expect(fmt("甲*。$ // 注\n乙")).toBe(page("甲。*$ // 注\n乙"));
    expect(fmt("甲*。//注\n乙")).toBe(page("甲。*//注\n乙"));
    expect(fmt("甲*。#乙")).toBe(page("甲。*#乙"));
    expect(fmt("甲*#乙")).toBe(page("甲*#乙"));
    expect(fmt("甲*$")).toBe(page("甲*$"));
    expect(fmt("甲*//注")).toBe(page("甲*//注"));
    expect(fmt("甲*】乙")).toBe(page("甲*】乙"));
    expect(fmt("甲*》乙")).toBe(page("甲*》乙"));
    expect(fmt("甲*#(增)乙")).toBe(page("甲*#(增)乙"));
  });

  it("行首的 * 与大字的 * 不换位", () => {
    expect(fmt("**，\n乙")).toBe(page("**，\n乙"));
    expect(fmt("*。又")).toBe(page("*。又"));
    expect(fmt("#甲*，乙")).toBe(page("#甲*，乙"));
    // 折行把下一行行首的逗号接到上一列末之后，第二遍格式化不再改动
    const once = formatDocument("@1\n\n#甲\n  \n，乙\n").text;
    expect(once).toBe("@1\n\n#甲\n**，\n乙\n");
    expect(formatDocument(once).text).toBe(once);
  });

  it("注释里的 * 不动；页码行不动", () => {
    expect(fmt("甲。//：*乙\n丙*。")).toBe(page("甲。//：*乙\n丙。*"));
    expect(formatStars("@1 // *。\n\n甲乙\n").text).toBe("@1 // *。\n\n甲乙\n");
  });

  it("版式不变，幂等", () => {
    for (const source of ["甲*。乙丙", "甲*。【說文】乙", "甲*。\n乙", "甲*。*。\n\n#乙\n丙"]) {
      const text = page(source);
      const once = formatStars(text).text;
      expect(visibleLayout(gj2ir(once))).toEqual(visibleLayout(gj2ir(text)));
      expect(formatStars(once)).toEqual({ text: once, count: 0 });
    }
  });

  it("接入 formatDocument：折行之前换位，结果里没有标点前置的 *；通知用的计数", () => {
    const source = page("具也*。\n\n又備也。");
    const r = formatDocument(source);
    expect(misplacedStars(r.text)).toEqual([]);
    expect(r.stars).toBe(1);
    expect(r.text).toBe(page("具也。*\n又備也。"));
    expect(formatDocument(r.text).stars).toBe(0);
    // 空格先转成 * 再换位；折行之后 * 是右列的最后一格
    expect(formatDocument(page("具也 。又備也")).text).toBe(page("具也。*\n又備也"));
  });
});

describe("formatStars 全语料不变量：版式不变、幂等；格式化之后没有位置不对的 *", () => {
  const dir = fileURLToPath(new URL("../../../datasets/kangxi-gold/annotations", import.meta.url));
  const files = readdirSync(dir).filter((f) => f.endsWith(".gj"));

  it("语料文件非空", () => expect(files.length).toBeGreaterThan(0));

  for (const f of files) {
    it(f, () => {
      const src = readFileSync(`${dir}/${f}`, "utf-8");
      const once = formatStars(src);
      expect(visibleLayout(gj2ir(once.text))).toEqual(visibleLayout(gj2ir(src)));
      expect(formatStars(once.text).count).toBe(0);
      expect(misplacedStars(formatDocument(src).text)).toEqual([]);
    }, 20_000);
  }
});
