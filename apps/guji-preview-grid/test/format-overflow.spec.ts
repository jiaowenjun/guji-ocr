// 格式化之后截去排不进版面的页尾：溢出按排版引擎算（第 9 大列起），截断之后是定稿；语料里凡是溢出的页都按同一套规矩截。
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { formatDocument } from "../src/components/dataset/format-document";
import { TRUNCATE_EVENT, overflowNote, truncateOverflow } from "../src/components/dataset/format-overflow";
import { applyOps } from "../scripts/dataset-save-plugin";
import { KANGXI_DATASET, parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";

const layout = KANGXI_DATASET.layout;
const bands = (text: string) => layout3(parseKangxiDocument(text))[0].bands.length;
const fmt = (text: string) => formatDocument(text, layout).text;
/** 一条排满的大列：字头占 2 行，44 个小字两小列各 22 行 */
const column = "#甲\n" + "乙".repeat(44) + "\n";
/** 8 条大列正好排满，再有一个字头就排到第 9 条 */
const full = "@1\n\n" + column.repeat(8);
const spill = full + "#丁\n戊戊戊戊\n";

describe("truncateOverflow：排不进版面的页尾", () => {
  it("排得下就不截：8 条大列正好排满", () => {
    expect(bands(fmt(full))).toBe(8);
    expect(truncateOverflow(fmt(full), layout)).toBeNull();
    expect(truncateOverflow(fmt("@1\n\n#甲\n乙乙\n"), layout)).toBeNull();
    expect(truncateOverflow(fmt(spill))).toBeNull(); // 没给版式就不动
  });

  it("第 9 大列起截去：截在第 9 大列第一个字之前，放不下的字头的 # 不留；改动施行回去就是截断后的文本", () => {
    const formatted = fmt(spill);
    expect(bands(formatted)).toBe(9);
    const cut = truncateOverflow(formatted, layout, 7)!;
    expect(cut.text).toBe(fmt(full));
    expect(cut).toMatchObject({ bands: 9, expected: 8, count: 5, head: "丁戊戊戊戊" });
    expect(cut.change).toEqual({ ops: [{ from: fmt(full).length - 1, to: formatted.length, insert: "\n" }], event: TRUNCATE_EVENT, t: 7 });
    // 第 9 大列的四个小字均分成两小列，连同前面的空行和字头的 # 一起截去
    expect(formatted.slice(fmt(full).length - 1, formatted.length)).toBe("\n\n#丁\n戊戊\n戊戊\n");
    expect(applyOps(formatted, cut.change.ops)).toBe(cut.text);
  });

  it("截断处前面悬空的写法记号不是内容：圈注的 #(、书名的 【 一并去掉", () => {
    // 第 9 大列以带圈的字头开头
    const circled = truncateOverflow(fmt(full + "#(三)丁\n戊戊\n"), layout)!;
    expect(circled.text).toBe(fmt(full));
    // 第 9 大列以一段小字开头的书名开头：【 留在第 8 大列末尾，内容在第 9 大列
    const titled = truncateOverflow(fmt(full + "【集韻】居之切，音咨。\n"), layout)!;
    expect(titled.text).toBe(fmt(full));
    expect(titled.count).toBe(10); // 连标点和书名号一起数
  });

  it("页尾的注释行（页尾待核）不是正文：留在最后，不算在截去的字数里", () => {
    const note = "// 页尾待核：OCR 余文「集韻」4 字，库文邻文「丁戊」，请核对末列原图";
    const cut = truncateOverflow(fmt(spill + note + "\n"), layout)!;
    expect(cut.text).toBe(`${fmt(full)}${note}\n`);
    expect(cut.count).toBe(5);
    expect(applyOps(fmt(spill + note + "\n"), cut.change.ops)).toBe(cut.text);
  });

  it("截断之后是定稿：再格式化一字不变、再截不动、排得进版面", () => {
    for (const source of [spill, spill + "#(三)丁\n戊戊\n", full + "【集韻】居之切，音咨。\n", spill + "// 页尾待核：x\n"]) {
      const cut = truncateOverflow(fmt(source), layout)!;
      expect(fmt(cut.text)).toBe(cut.text);
      expect(truncateOverflow(cut.text, layout)).toBeNull();
      expect(bands(cut.text)).toBe(8);
    }
  });

  it("通知里说明排了几条、截了多少、从哪里起；截得长时只引开头十个字", () => {
    const cut = truncateOverflow(fmt(spill), layout)!;
    expect(overflowNote(cut)).toBe("正文排了 9 大列、版面只有 8 大列，第 9 大列起的 5 字已截去（自「丁戊戊戊戊」起）");
    const long = truncateOverflow(fmt(full + "#丁\n" + "戊己庚辛壬癸".repeat(30) + "\n#戊\n己己\n"), layout)!;
    // 溢出的部分里还有一个字头：字头的 # 不算字
    expect([long.bands, long.count, long.head]).toEqual([12, 184, "丁戊己庚辛壬癸戊己庚"]);
    expect(TRUNCATE_EVENT).toBe("input.format-truncate");
  });

  it("语料里凡是格式化之后溢出的页：截去之后都是定稿，历史里那一步改动施行回去就是截断后的文本", () => {
    const dir = fileURLToPath(new URL("../../../datasets/kangxi-gold/annotations", import.meta.url));
    const cut: string[] = [];
    for (const file of readdirSync(dir).filter((f) => f.endsWith(".gj")).sort()) {
      const formatted = fmt(readFileSync(`${dir}/${file}`, "utf8"));
      const overflow = truncateOverflow(formatted, layout);
      if (!overflow) continue;
      cut.push(file);
      expect(fmt(overflow.text), file).toBe(overflow.text);
      expect(truncateOverflow(overflow.text, layout), file).toBeNull();
      expect(bands(overflow.text), file).toBeLessThanOrEqual(8);
      expect(applyOps(formatted, overflow.change.ops), file).toBe(overflow.text);
      // 页尾原本是注释行的，截断之后它仍是最后一行
      const last = (source: string) => source.trimEnd().split("\n").at(-1)!;
      if (last(formatted).trimStart().startsWith("//")) expect(last(overflow.text), file).toBe(last(formatted));
    }
    expect(cut.length).toBeGreaterThan(0);
  }, 120_000);
});
