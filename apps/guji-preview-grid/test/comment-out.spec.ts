// 工具栏「注释」的判定：往哪里插注释符 //：、做完光标在哪、什么时候不插。
// 末尾在语料页上扫一遍：任意位置注释之后，被注释的字不再排进版面；格式化原样留着注释，仍是不动点。
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { COMMENT_MARK, planComment, type CommentPlan } from "../src/components/dataset/comment-out";
import { formatDocument } from "../src/components/dataset/format-document";
import { parseKangxiDocument as gj2ir } from "../src/datasets/kangxi";
import { scanInline } from "../src/parser/inline-tokens";
import { visibleLayout } from "./helpers/visible-layout";

type Insert = Extract<CommentPlan, { kind: "insert" }>;
/** 把方案落到文本上 */
const apply = (source: string, plan: Insert) =>
  [...plan.inserts].reduceRight((out, at) => out.slice(0, at) + COMMENT_MARK + out.slice(at), source);
/** 版面上的每一格（不看源文本的空白） */
const cells = (gj: string) => visibleLayout(gj2ir(gj)).pages;
/** 每页的格数 */
const cellCounts = (gj: string) => cells(gj).map((page) => page.bands.reduce((n, band) => n + band.cells.length, 0));

describe("planComment：往哪里插注释符", () => {
  // 行号：0 页码，1 空行，2 大字，3 正文，4 正文，5 空行，6 正文，7 注释行，8 正文，9 文件末尾换行后的空行
  const text = [
    "@726",
    "",
    "#𠡦",
    "大周泰山𥓓。*【唐史】作𠡦。𠡦字原刻作𠦚。",
    "取大周帝業。",
    "",
    "千千萬萬年之意。",
    "// 页尾待核：OCR 余文「佛放患怳」9 字",
    "尾行。",
  ].join("\n") + "\n";
  const lines = text.split("\n");
  const starts = lines.map((_, i) => lines.slice(0, i).reduce((n, line) => n + line.length + 1, 0));
  const at = (needle: string, from = 0) => { const i = text.indexOf(needle, from); if (i < 0) throw new Error(`找不到 ${needle}`); return i; };

  it("没有选区：在光标处插一个注释符，光标到行尾成了注释；光标留在原处（注释符之前）", () => {
    const cursor = at("𠡦字原刻");
    const plan = planComment(text, cursor, cursor);
    expect(plan).toEqual({ kind: "insert", inserts: [cursor], caret: cursor });
    expect(apply(text, plan)).toBe(text.replace("作𠡦。𠡦字原刻", "作𠡦。//：𠡦字原刻"));
  });

  it.each([
    ["行首", starts[4]],
    ["行尾（注释符后面是空的）", starts[4] + "取大周帝業。".length],
  ] as const)("光标在%s：也在光标处插", (_name, cursor) => {
    expect(planComment(text, cursor, cursor)).toEqual({ kind: "insert", inserts: [cursor], caret: cursor });
  });

  it("光标在空行上：插出来是一个只有注释符的注释行", () => {
    expect(apply(text, planComment(text, starts[5], starts[5])).split("\n")[5]).toBe("//：");
  });

  it("选区在一行之内：只在选区起点插，光标落到选区末尾", () => {
    const [a, b] = [at("【唐史】"), at("字原刻")];
    const plan = planComment(text, a, b);
    expect(plan).toEqual({ kind: "insert", inserts: [a], caret: b + COMMENT_MARK.length });
    expect(apply(text, plan)).toContain("*//：【唐史】作𠡦。𠡦字原刻");
  });

  it("选区跨行：首行从选区起点注到行尾，选区里后面每一行行首各加一个；光标落在选区末尾", () => {
    const [a, b] = [at("【唐史】"), at("萬年")];
    const plan = planComment(text, a, b);
    // 中间的空行没有可注释的字，不加；光标落在改后文本里选区末尾的地方（三个注释符都在它前面）
    expect(plan).toEqual({ kind: "insert", inserts: [a, starts[4], starts[6]], caret: b + COMMENT_MARK.length * 3 });
    // 「萬年」匹配在第二个萬上：光标落在它的正前面——选区最后一个字之后
    if (plan.kind !== "insert") throw new Error("应当插入");
    const done = apply(text, plan);
    expect(done.startsWith("萬年之意。", plan.caret)).toBe(true);
    expect(done.endsWith("//：千千萬", plan.caret)).toBe(true);
    expect(apply(text, plan).split("\n").slice(3, 7)).toEqual([
      "大周泰山𥓓。*//：【唐史】作𠡦。𠡦字原刻作𠦚。",
      "//：取大周帝業。",
      "",
      "//：千千萬萬年之意。",
    ]);
  });

  it("选区末尾落在某一行行首：这一行一个字也没选中，不算", () => {
    const [a, b] = [at("【唐史】"), starts[6]];
    const plan = planComment(text, a, b);
    expect(plan).toEqual({ kind: "insert", inserts: [a, starts[4]], caret: b + COMMENT_MARK.length * 2 });
    expect(apply(text, plan).split("\n")[6]).toBe("千千萬萬年之意。");
    expect(apply(text, plan).startsWith("千千萬萬年之意。", plan.caret)).toBe(true);
  });

  it("选区只到首行行尾再一个换行（下一行行首）：同上，下一行不注释", () => {
    const [a, b] = [at("【唐史】"), starts[4]];
    const plan = planComment(text, a, b);
    expect(plan).toEqual({ kind: "insert", inserts: [a], caret: b + COMMENT_MARK.length });
    if (plan.kind !== "insert") throw new Error("应当插入");
    // 光标落在下一行行首（没有选中的那一行不动）
    expect(apply(text, plan).startsWith("取大周帝業。", plan.caret)).toBe(true);
    expect(apply(text, plan).endsWith("\n", plan.caret)).toBe(true);
  });

  it("选区里已经是注释的行不重复加；首行的选区起点已在注释里，首行不插", () => {
    // 从注释行的注释里面选到下一行
    const [a, b] = [at("页尾待核"), at("尾行") + 2];
    const plan = planComment(text, a, b);
    expect(plan).toEqual({ kind: "insert", inserts: [starts[8]], caret: b + COMMENT_MARK.length });
    expect(apply(text, plan).split("\n").slice(7)).toEqual(["// 页尾待核：OCR 余文「佛放患怳」9 字", "//：尾行。", ""]);
    // 从正文选到注释行：注释行保持原样
    const [c, d] = [at("千千"), at("余文")];
    expect(planComment(text, c, d)).toEqual({ kind: "insert", inserts: [c], caret: d + COMMENT_MARK.length });
  });

  it("光标到行尾已经是注释：不插，说明原因", () => {
    const cursor = at("余文");
    expect(planComment(text, cursor, cursor)).toEqual({ kind: "skip", reason: "光标到行尾已经是注释" });
    // 选区全落在注释里
    expect(planComment(text, at("OCR 余文"), at("9 字"))).toEqual({ kind: "skip", reason: "选区里的字已经是注释" });
    // 选区起点在注释里、后面只有空行和注释行：同样不插
    expect(planComment(text, cursor, at("尾行"))).toEqual({ kind: "skip", reason: "选区里的字已经是注释" });
  });

  it("选区两头不分先后；位置越界按文本范围截取", () => {
    const [a, b] = [at("【唐史】"), at("萬年")];
    expect(planComment(text, b, a)).toEqual(planComment(text, a, b));
    // 整篇：首行行首插一个，其后每个有字的非注释行行首各一个；文件末尾换行后的空行不算
    expect(planComment(text, -5, 99999)).toEqual({
      kind: "insert", inserts: [0, starts[2], starts[3], starts[4], starts[6], starts[8]], caret: text.length + COMMENT_MARK.length * 6,
    });
    expect(planComment("", 0, 0)).toEqual({ kind: "insert", inserts: [0], caret: 0 });
  });

  it("插的位置从小到大、都在文本范围内；从光标到行尾的字不再排进版面", () => {
    const [a, b] = [at("【唐史】"), at("萬年")];
    const plan = planComment(text, a, b);
    if (plan.kind !== "insert") throw new Error("应当插入");
    expect([...plan.inserts].sort((x, y) => x - y)).toEqual(plan.inserts);
    expect(plan.inserts.every((p) => p >= 0 && p <= text.length && text[p] !== undefined)).toBe(true);
    const commented = apply(text, plan);
    // 与「把这些字删掉」排出同一版：注释不印出、不占格
    const removed = [
      ...lines.slice(0, 3), "大周泰山𥓓。*", "", "", "", "", ...lines.slice(7),
    ].join("\n");
    expect(cells(commented)).toEqual(cells(removed));
    expect(cells(commented)).not.toEqual(cells(text));
    // 词法：首行从注释符起是注释，前面的字不变；后两行整行是注释
    const tokens = commented.split("\n").slice(3, 7).map((line) => scanInline(line).tokens);
    expect(tokens[3].map((t) => t.kind)).toEqual(["comment"]);
    expect(tokens[1].map((t) => t.kind)).toEqual(["comment"]);
    // 注释符之前的词元与原来一模一样
    const mark = tokens[0].findIndex((t) => t.kind === "comment");
    expect(tokens[0].slice(0, mark)).toEqual(scanInline("大周泰山𥓓。*").tokens);
    expect(tokens[0][mark]).toMatchObject({ kind: "comment", from: "大周泰山𥓓。*".length });
  });

  it("格式化原样留着注释：行内注释跟在它前面那个字后面，行首注释独占一行；格式化两遍不变", () => {
    const [a, b] = [at("𠡦字原刻"), at("𠡦字原刻")];
    const inline = apply(text, planComment(text, a, b));
    const formatted = formatDocument(inline, undefined).text;
    expect(formatted).toContain("作𠡦。//：𠡦字原刻作𠦚。");
    expect(formatDocument(formatted).text).toBe(formatted);
    // 被注释的字格式化之后仍然不印出
    expect(cellCounts(formatDocument(inline).text)).toEqual(
      cellCounts(formatDocument(text.replace("𠡦字原刻作𠦚。", "")).text));
  });
});

describe("语料页上任意位置注释之后", () => {
  const dir = fileURLToPath(new URL("../../../datasets/kangxi-gold/annotations", import.meta.url));
  const files = readdirSync(dir).filter((f) => f.endsWith(".gj")).sort();
  // 每隔 17 页取一页；每页取三个位置：正文中一行（按行号居中）的行首与行中、最后一行正文的行首
  const sampled = files.filter((_f, i) => i % 17 === 0).map((f) => {
    const gj = readFileSync(`${dir}/${f}`, "utf-8");
    const lines = gj.split("\n");
    const content = lines.flatMap((line, i) => (line.trim() && !/^\s*\/\//.test(line) && !/^@\d+/.test(line) ? [i] : []));
    const mid = content[Math.floor(content.length / 2)] ?? 0;
    const last = content.at(-1) ?? 0;
    // 行中：按字（码点）取一半，再换成 UTF-16 偏移——别把一个字劈成两半
    const chars = [...(lines[mid] ?? "").replace(/\s+$/, "")];
    const half = chars.slice(0, Math.floor(chars.length / 2)).join("").length;
    return { f, gj, cases: [{ line: mid, col: 0 }, { line: mid, col: half }, { line: last, col: 0 }] };
  });

  it("取到了页", () => expect(sampled.length).toBeGreaterThan(20));

  for (const { f, gj, cases } of sampled) {
    for (const { line, col } of cases) {
      it(`${f} 第 ${line + 1} 行第 ${col} 字处`, () => {
        const lines = gj.split("\n");
        const start = lines.slice(0, line).reduce((n, l) => n + l.length + 1, 0);
        const at0 = start + Math.min(col, lines[line].replace(/\s+$/, "").length);
        // 光标之前已经有 // 的，这里本来就是注释
        if (lines[line].slice(0, at0 - start).includes("//")) return;
        const plan = planComment(gj, at0, at0);
        if (plan.kind !== "insert") throw new Error("应当插入");
        expect(plan).toEqual({ kind: "insert", inserts: [at0], caret: at0 });
        const commented = apply(gj, plan);
        const tail = lines[line].slice(at0 - start);
        expect(commented.slice(at0, at0 + COMMENT_MARK.length + tail.length)).toBe(COMMENT_MARK + tail);
        // 注释不印出、不占格：与把这些字删掉排出同一版
        const removed = [...lines.slice(0, line), lines[line].slice(0, at0 - start), ...lines.slice(line + 1)].join("\n");
        expect(cells(commented)).toEqual(cells(removed));
        // 格式化原样留着注释，且是不动点
        const formatted = formatDocument(commented).text;
        expect(formatted).toContain(COMMENT_MARK + tail.replace(/\s+$/, ""));
        expect(formatDocument(formatted).text).toBe(formatted);
      });
    }
  }
});
