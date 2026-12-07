// 工具栏「《》→【】」（书名号归一化）的判定：哪些书名号换成对的书名框、哪些不成对的不动、注释里的不动。
// 末尾在语料页上扫一遍：换出来的框都由配对的 》 收口（或开到页尾等下一页）、原有的框不裂不挪、
// 没有因为换而多出续框、排出的字格与换前一模一样、再点不变。
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { formatBrackets } from "../src/components/dataset/format-brackets";
import { planTitleMarks, type TitleMarkPlan } from "../src/components/dataset/title-marks";
import { gj2ir } from "../src/ir/gj2ir";
import { parseKangxiDocument as parseKangxi } from "../src/datasets/kangxi";
import type { IRBookOverlay } from "../src/ir/types";
import { visibleLayout } from "./helpers/visible-layout";

/** 把方案落到文本上（各处等长，先后无关） */
const apply = (source: string, plan: TitleMarkPlan) =>
  plan.kind === "replace" ? plan.ops.reduce((out, { from, to, insert }) => out.slice(0, from) + insert + out.slice(to), source) : source;
/** 每行的注释部分（第一个 // 起到行尾）；没有注释的行是空串 */
const comments = (text: string) => text.split("\n").map((line) => { const i = line.indexOf("//"); return i < 0 ? "" : line.slice(i); });
/** 正文里的书名号（注释里的不算） */
const marks = (text: string) =>
  text.split("\n").map((line) => { const i = line.indexOf("//"); return i < 0 ? line : line.slice(0, i); }).join("\n").match(/[《》]/g) ?? [];
/** 版面上的每一格（不看源文本的空白，也不看书名框） */
const cells = (gj: string) => visibleLayout(parseKangxi(gj)).pages.map((page) => page.bands.map(({ cells: c }) => c));
/** 文档里的书名框，按开框的先后：[本页开的还是续框, 收没收, 框住的原文] */
const frames = (gj: string) => {
  const doc = gj2ir(gj);
  return doc.overlays.flatMap((o): string[][] => {
    if (o.kind !== "book-title") return [];
    const inner = [...o.spans].map((s) => {
      const line = doc.pages.flatMap((p) => p.bands.flatMap((b) => b.lines)).find((l) => l.id === s.line)!;
      // range 按码点计（夹具里有增补平面的字，不能按 UTF-16 单元截）
      return [...line.elements.map((e) => e.text).join("")].slice(...s.range).join("");
    }).join("").replace(/[，。；、：·\s]/g, "");
    return [[o.openedHere ? "本页开" : "续框", o.closed ? "收" : "开着", inner].join(" ")];
  });
};
/** 版面上的书名框：[上边开口, 下边开口] */
const boxes = (gj: string) => visibleLayout(parseKangxi(gj)).pages.map((page) => page.books.map((b) => [b.openTop, b.openBottom]));

describe("planTitleMarks：成对的书名号换成书名框", () => {
  // 行号：0 页码，1 空行，2 大字，3 正文（一对），4 正文（一对＋行内注释里有一对），5–6 跨行的一对＋混写【說文》長箋】，
  // 7 整行注释（里头有一对），8 页中行首的孤儿闭括号
  const lines = [
    "@726",
    "",
    "#𠡦",
    "大周泰山𥓓。*【唐史】作𠡦。《說文》𠡦字原刻作𠦚。",
    "取大周帝業。《正字通》俗𠦚字 //：見《字彙》",
    "千千萬萬年之意。《集",
    "韻》音同。*又【說文》長箋】俗作𠦚。",
    "// 页尾待核：OCR 余文《某書》9 字",
    "》孤兒。",
  ];
  const text = lines.join("\n") + "\n";
  const starts = lines.map((_, i) => lines.slice(0, i).reduce((n, line) => n + line.length + 1, 0));
  /** 一对书名号的两个改动 */
  const pair = (at: number) => {
    const close = at + text.slice(at).indexOf("》");
    return [{ from: at, to: at + 1, insert: "【" }, { from: close, to: close + 1, insert: "】" }];
  };

  it("正文里成对的逐个换：位置从小到大、每处一个字符", () => {
    expect(planTitleMarks(text)).toEqual({
      kind: "replace",
      // 第 3 行《說文》、第 4 行《正字通》、第 5–6 行跨行的《集韻》
      ops: [
        ...pair(starts[3] + "大周泰山𥓓。*【唐史】作𠡦。".length),
        ...pair(starts[4] + "取大周帝業。".length),
        ...pair(starts[5] + "千千萬萬年之意。".length),
      ],
      count: 3,
      // 【說文》長箋】里的》在【开着的框里；第 8 行行首的》没有配对的《
      left: 2,
    });
  });

  it("换的是等长的字符：除书名号外每个字符的位置不挪，注释一字不改", () => {
    const plan = planTitleMarks(text);
    const done = apply(text, plan);
    expect(done).toHaveLength(text.length);
    const swapped = new Set(plan.kind === "replace" ? plan.ops.map(({ from }) => from) : []);
    const others = (s: string) => s.split("").filter((_ch, i) => !swapped.has(i)).join("");
    expect(others(done)).toBe(others(text));
    expect(comments(done)).toEqual(comments(text));
    // 正文里留下的正是那两个不成对的
    expect(marks(done)).toEqual(["》", "》"]);
    expect(done).toContain("韻】音同。*又【說文》長箋】俗作𠦚。\n// 页尾待核：OCR 余文《某書》9 字\n》孤兒。");
  });

  it.each([
    ["两对", "@1\n\n甲《乙》丙《丁》戊\n", 2, 0],
    ["书名跨到下一页：本页只剩开括号，也换", "@2712\n\n甲。○按字見《廣\n", 1, 0],
    ["上一页书名的收尾在本页页首：换，计一处", "@2341\n\n乙》丙。丁\n", 1, 0],
    ["一对加页首的收尾：按闭括号数计", "@1\n\n乙》丙。《丁》戊\n", 2, 0],
    ["下一页页首的收尾、上一页没有开括号：同样换", "@1\n\n甲乙。\n\n@2\n\n丙》丁。\n", 1, 0],
    ["页中的行首孤儿闭括号：不换，报数", "@1\n\n甲。《乙》丙。\n》丁。\n", 1, 1],
    ["连打的两个闭括号：后一个不换，报数", "@813\n\n平也。○按《正字通》》云：非。\n", 1, 1],
    ["《說文》長箋》：后一个不成对，不换，报数", "@1834\n\n《說文》長箋》乙\n", 1, 1],
    ["页中的一行里带字的孤闭括号：不是页首，不换，报数", "@1\n\n#甲\n甲乙。《丙》丁。\n戊己》庚。\n", 1, 1],
  ])("%s", (_name, page, count, left) => {
    expect(planTitleMarks(page)).toEqual({ kind: "replace", ops: expect.any(Array), count, left });
  });

  it.each([
    ["【說文》長箋】：《 在【开着的框里", "@1797\n\n甲。*又【說文》長箋】乙。\n"],
    ["【徐鍇《說文》繫傳】：一对都在【开着的框里", "@1851\n\n【字彙】古僾字。【徐鍇《說文》繫傳】向風而行，\n"],
    ["跨行的混写", "@2271\n\n#甲\n【說\n文》\n\n長箋】同亂。\n"],
    ["【唐本《說：《 嵌在【开着的框里", "@2170\n\n修也。*又【唐本《說\n#乙\n丙丁。\n"],
    ["页首的收尾后面还有闭框：整段在上一页开着的框里", "@2262\n\n文》雘字註】引書惟其𢾅丹雘。\n"],
    ["页首行首就是闭括号、前面没有字", "@1\n\n》乙丙。\n"],
    ["页中的一行里带字的孤闭括号", "@1\n\n#甲\n甲乙。\n丙丁》戊。\n"],
  ])("%s：没有成对的，不换，报出个数", (_name, page) => {
    expect(planTitleMarks(page)).toEqual({ kind: "skip", reason: `${marks(page).length} 个《》不成对，没换` });
  });

  it.each([
    ["没有书名号", "@726\n\n#𠡦\n大周泰山𥓓。*【唐史】作𠡦。\n"],
    ["已经是书名框", "@622\n\n𡘋音胷。【徐曰】惡不可居。\n"],
    ["只有注释里有", "@726\n\n#𠡦\n大周泰山𥓓。//：見《字彙》\n// 页尾待核：《某書》9 字\n"],
    ["空文本", ""],
  ])("%s：不换，说明原因", (_name, page) => {
    expect(planTitleMarks(page)).toEqual({ kind: "skip", reason: "没有《》" });
  });

  it("换前换后排出的字格一模一样（书名号与书名框都不占格）：成对的成了框，原有的框原样", () => {
    const done = apply(text, planTitleMarks(text));
    expect(cells(done)).toEqual(cells(text));
    // 换之前：唐史一个框；混写的【說文》長箋】是一个框。换之后多了三对，混写的还是一个框
    expect(frames(text)).toEqual(["本页开 收 唐史", "本页开 收 說文》長箋"]);
    expect(frames(done)).toEqual(["本页开 收 唐史", "本页开 收 說文", "本页开 收 正字通", "本页开 收 集韻", "本页开 收 說文》長箋"]);
  });

  it("书名跨页：上一页只剩开括号、下一页页首是收尾，换完是同一个跨页的框", () => {
    const two = "@1\n\n#甲\n甲也。音《乙\n\n@2\n\n丙》丁也。\n戊己。\n";
    const plan = planTitleMarks(two);
    expect(plan).toMatchObject({ kind: "replace", count: 1, left: 0 });
    const done = apply(two, plan);
    expect(done).toBe("@1\n\n#甲\n甲也。音【乙\n\n@2\n\n丙】丁也。\n戊己。\n");
    expect(frames(done)).toEqual(["本页开 收 乙丙"]);
    expect(boxes(done)).toEqual([[[false, true]], [[true, false]]]);
  });

  it("上一页缺了开括号：页首的收尾换完是上边开口的续框；本页只剩开括号的，框开到页尾", () => {
    const head = apply("@2341\n\n易》曰：日𣅛之離。【註】今俗別作\n", planTitleMarks("@2341\n\n易》曰：日𣅛之離。【註】今俗別作\n"));
    expect(head).toBe("@2341\n\n易】曰：日𣅛之離。【註】今俗別作\n");
    expect(frames(head)).toEqual(["续框 收 易", "本页开 收 註"]);
    expect(boxes(head)).toEqual([[[false, false], [true, false]]]); // 前半行在右栏（先读）
    const tail = apply("@2712\n\n甲。○按字見《廣\n", planTitleMarks("@2712\n\n甲。○按字見《廣\n"));
    expect(tail).toBe("@2712\n\n甲。○按字見【廣\n");
    expect(frames(tail)).toEqual(["本页开 开着 廣"]);
    expect(boxes(tail)).toEqual([[[false, true]]]);
  });

  it("换完就是标准写法：格式化里的括号归一步不再动它；再点一次只报没换的", () => {
    const done = apply(text, planTitleMarks(text));
    expect(formatBrackets(done)).toEqual({ text: done, count: 0 });
    expect(planTitleMarks(done)).toEqual({ kind: "skip", reason: "2 个《》不成对，没换" });
    const clean = apply("@1\n\n甲《乙》丙\n", planTitleMarks("@1\n\n甲《乙》丙\n"));
    expect(planTitleMarks(clean)).toEqual({ kind: "skip", reason: "没有《》" });
  });
});

describe("语料页上书名号归一之后", () => {
  const dir = fileURLToPath(new URL("../../../datasets/kangxi-gold/annotations", import.meta.url));
  const files = readdirSync(dir).filter((f) => f.endsWith(".gj")).sort();
  const pages = files.map((f) => ({ f, gj: readFileSync(`${dir}/${f}`, "utf-8") }))
    .filter(({ gj }) => planTitleMarks(gj).kind === "replace");
  const books = (source: string) => gj2ir(source).overlays.filter((o): o is IRBookOverlay => o.kind === "book-title");
  const key = (o: IRBookOverlay) => `${o.openedHere}:${o.closed}:${o.src}`;

  it("取到了页", () => expect(pages.length).toBeGreaterThan(100));

  for (const { f, gj } of pages) {
    it(`${f}`, () => {
      const plan = planTitleMarks(gj);
      if (plan.kind !== "replace") throw new Error("应当替换");
      // 逐处：等长、从小到大、换掉的确实是书名号，换成的是同一种框的另一半
      expect(plan.ops.map(({ from }) => from)).toEqual(plan.ops.map(({ from }) => from).sort((a, b) => a - b));
      for (const { from, to, insert } of plan.ops) {
        expect(`${gj[from]}${insert}`).toMatch(/^(《【|》】)$/);
        expect(to - from, `${from} 处的长度`).toBe(1);
      }
      const done = apply(gj, plan);
      // 正文里留下的书名号正是没换的那些；注释一字不改；处数与换掉的个数对得上
      const kept = marks(done).length;
      expect(kept).toBe(plan.left);
      expect(comments(done)).toEqual(comments(gj));
      expect(plan.count).toBe(Math.ceil((marks(gj).length - kept) / 2));
      // 再点不变：没有可换的了，报出的还是这些没换的
      expect(planTitleMarks(done)).toEqual({ kind: "skip", reason: kept ? `${kept} 个《》不成对，没换` : "没有《》" });
      // 排出的字格与换前一模一样
      expect(cells(done)).toEqual(cells(gj));
      // 换出来的框（《 开的）由换过的 》 收口，或者开到页尾等下一页；原有的框一条不多、一条不少、范围不挪；
      // 续框多出来的只能收在换过的页首收尾上——没有因为换而裂开或多出的框
      const opens = new Set(plan.ops.filter(({ insert }) => insert === "【").map(({ from }) => from));
      const closes = new Set(plan.ops.filter(({ insert }) => insert === "】").map(({ from }) => from));
      const before = new Map<string, number>();
      for (const o of books(gj)) before.set(key(o), (before.get(key(o)) ?? 0) + 1);
      for (const o of books(done)) {
        const from = o.src[0], to = o.src[1];
        if (from !== undefined && opens.has(from)) {
          expect((to !== undefined && closes.has(to - 1)) || (!o.closed && to === gj.length), `${f} 换出来的框 ${o.src}`).toBe(true);
        } else {
          const same = before.get(key(o)) ?? 0;
          if (same > 0) before.set(key(o), same - 1);
          else expect(!o.openedHere && to !== undefined && closes.has(to - 1), `${f} 多出的框 ${o.src}`).toBe(true);
        }
      }
      expect([...before.values()].every((n) => n === 0)).toBe(true);
    });
  }
});
