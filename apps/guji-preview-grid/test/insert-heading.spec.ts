// 「插入标题行」的判定是纯函数；语料里带部题行的部首起始页，去掉那一行后应原样插回。
// 工具栏按钮本身（真实编辑器、jsdom）在 insert-heading-button.spec.ts。
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { planHeadingInsertion, type HeadingPlan } from "../src/components/dataset/insert-heading";
import { kangxiEntries, kangxiHeading } from "../src/semantics/kangxi";

const plan = planHeadingInsertion;
/** 按计划改文本；skip 时原样 */
const apply = (gj: string, p: HeadingPlan): string => (p.kind === "insert" ? gj.slice(0, p.from) + p.insert + gj.slice(p.from) : gj);

describe("插入标题行的判定", () => {
  it("页首第一个字头是部首：在它前面插入 #**X部$ 和一个空行", () => {
    const draft = "@694\n\n#勹\n【唐韻】【集韻】𠀤布交切，音苞。\n";
    const p = plan(draft);
    expect(p).toEqual({ kind: "insert", from: 6, insert: "#**勹部$\n\n", line: "#**勹部$" });
    const done = apply(draft, p);
    expect(done).toBe("@694\n\n#**勹部$\n\n#勹\n【唐韻】【集韻】𠀤布交切，音苞。\n");
    // 插进去的这一行认作标题，不进字头条；再判定一次不重复插
    expect(kangxiHeading("#**勹部$")).toEqual({ kind: "radical", text: "勹部", level: 3 });
    expect(kangxiEntries(done).map((e) => e.chars)).toEqual([["勹"]]);
    expect(plan(done)).toMatchObject({ kind: "skip", reason: "已有标题行 #**勹部$" });
  });

  it("部首条带着古文变体时仍以部首为准", () => {
    const gj = "@312\n\n#一，\n古文：\n#弌\n";
    expect(apply(gj, plan(gj))).toBe(gj.replace("#一，", "#**一部$\n\n#一，"));
  });

  it("上面已有书名、集名两行时，标题行排在它们之后、字头之前", () => {
    const gj = "@312\n\n#康熙字典$\n\n#*子集上$\n\n#一，\n";
    expect(apply(gj, plan(gj))).toBe(gj.replace("#一，", "#**一部$\n\n#一，"));
  });

  it("@页码 行与字头之间没有空行时补一个空行；字头前的注释留在原处", () => {
    expect(apply("@1\n#匕\n", plan("@1\n#匕\n"))).toBe("@1\n\n#**匕部$\n\n#匕\n");
    expect(apply("@1\n\n// 页首说明\n#匕\n", plan("@1\n\n// 页首说明\n#匕\n"))).toBe("@1\n\n// 页首说明\n\n#**匕部$\n\n#匕\n");
  });

  it.each([
    ["标准形", "@330\n\n#**丨部$\n\n#丨\n"],
    ["后面带注", "@398\n\n#康熙字典$\n\n#*子集中*二画$\n\n#**人部*⺅同$\n"],
    ["部首目录", "@557\n\n#**几部$\n\n#**刀部*刂同$\n"],
  ])("已有部题行（%s）不重复插", (_name, gj) => {
    expect(plan(gj)).toMatchObject({ kind: "skip", reason: expect.stringContaining("已有标题行") });
  });

  it("正文小字里恰好只有「X部」两个字的行不是部题行", () => {
    const gj = "@1\n\n#勹\n裹也。勹，象人曲形。\n入部\n";
    expect(apply(gj, plan(gj))).toBe(gj.replace("#勹", "#**勹部$\n\n#勹"));
  });

  it("页首第一个字头不是部首：本页不是部的起始页", () => {
    expect(plan("@695\n\n#勽\n【集韻】力救切\n")).toEqual({
      kind: "skip", reason: "页首第一个字头「勽」不是部首，本页不是部的起始页",
    });
    // 未编码字的占位 □ 不是汉字，不构成字头
    expect(plan("@1\n\n#□ // 未编码\n")).toMatchObject({ kind: "skip", reason: expect.stringContaining("没有字头") });
  });

  it("页首是上一页词条的续文时不插，哪怕本页第一个字头是部首字", () => {
    const reason = expect.stringContaining("续文");
    expect(plan("@401\n\n也。从人一，象三合之形。\n\n#十\n")).toMatchObject({ kind: "skip", reason });
    expect(plan("@1\n\n【唐韻】#匕\n")).toMatchObject({ kind: "skip", reason });
    // 字头本来就不是部首的续文页也报续文：这是更贴切的原因
    expect(plan("@313\n\n也。从人一，象三合之形。\n\n#丁\n")).toMatchObject({ kind: "skip", reason });
  });

  it("没有字头的页（空白页、纯续文页）没有可排标题行的位置", () => {
    expect(plan("@329\n")).toMatchObject({ kind: "skip", reason: expect.stringContaining("没有字头") });
    expect(plan("@401\n\n也。从人一，象三合之形。\n")).toMatchObject({ kind: "skip", reason: expect.stringContaining("没有字头") });
  });

  it("字头排在第一行（没有 @页码 行）时不插：插了首行就不是 @页码", () => {
    expect(plan("#匕\n")).toMatchObject({ kind: "skip", reason: expect.stringContaining("@页码") });
  });
});

describe("语料", () => {
  const dir = fileURLToPath(new URL("../../../datasets/kangxi-gold/annotations", import.meta.url));
  const files = readdirSync(dir).filter((f) => /^\d{4}\.gj$/.test(f));
  const source = (file: string) => readFileSync(`${dir}/${file}`, "utf8");
  const radicalTitle = (line: string) => kangxiHeading(line)?.kind === "radical";

  it("带部题行的部首起始页：去掉那一行，原样插回", () => {
    let restored = 0;
    for (const file of files) {
      const src = source(file);
      const lines = src.split("\n");
      const at = lines.findIndex(radicalTitle);
      // 只取标题行紧挨着第一个字头、字头即该部首的页（部首目录页一行一个标题，没有字头）
      const first = at < 0 ? undefined : kangxiEntries(src)[0];
      if (!first || first.line !== at + 2 || lines[at + 1] !== "" || first.chars[0] !== kangxiHeading(lines[at])!.text[0]) continue;
      const draft = [...lines.slice(0, at), ...lines.slice(at + 2)].join("\n");
      const p = plan(draft);
      expect(p, file).toMatchObject({ kind: "insert", line: lines[at] });
      expect(apply(draft, p), file).toBe(src);
      restored += 1;
    }
    // 下限只防这套回放空转：已入库的语料里这样的页已有十几页，新页随金标批次入库，数只会涨
    expect(restored).toBeGreaterThanOrEqual(10);
  });

  it("没有部题行的页：不插，或插的正是页首那个部首的标题行", () => {
    for (const file of files) {
      const src = source(file);
      if (src.split("\n").some(radicalTitle)) continue;
      const p = plan(src);
      if (p.kind === "skip") {
        expect(p.reason, file).not.toBe("");
        continue;
      }
      const next = apply(src, p);
      expect(kangxiHeading(next.slice(p.from).split("\n")[0]), file).toMatchObject({ kind: "radical" });
      expect(next.slice(0, p.from), file).toMatch(/^@\d+\n/);
      expect(kangxiEntries(next)[0].chars[0], file).toBe(kangxiHeading(p.line)!.text[0]);
    }
  });
});
