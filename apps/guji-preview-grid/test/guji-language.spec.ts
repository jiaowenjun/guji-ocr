import { describe, expect, it } from "vitest";
import { nextGujiToken } from "../src/components/editor/guji-language";
function segments(line: string, book = false) {
  const result: Array<[string, string]> = [];
  for (let pos = 0; pos < line.length;) {
    const t = nextGujiToken(line, pos, book);
    expect(t.next).toBeGreaterThan(pos);
    result.push([line.slice(pos, t.next), t.tok ?? "plain"]);
    pos = t.next; book = t.inBookAfter;
  }
  return result;
}
describe("line-scoped large highlighting", () => {
  it("keeps all content after # large, without 古文 or punctuation size inference", () => {
    expect(segments("#甲古文乙Ab𠀀")).toEqual([["#甲古文乙Ab𠀀", "strong"]]);
    expect(segments("#甲，乙")).toEqual([["#甲", "strong"], ["，", "comment"], ["乙", "strong"]]);
    expect(segments("古文：㘳").at(-1)).toEqual(["㘳", "plain"]);
    expect(segments("#(5)（z）𠂂")).toEqual([["#(5)（z）𠂂", "strong"]]);
  });
  it("marks explicit blanks independently of size and excludes comments", () => {
    expect(segments("#**甲// #注")).toEqual([["#", "strong"], ["**", "escape"], ["甲", "strong"], ["// #注", "comment"]]);
    expect(segments("#甲")[0][1]).toBe("strong");
    expect(segments("乙")[0][1]).toBe("plain");
    expect(segments("  甲")).toEqual([["  ", "escape"], ["甲", "plain"]]);
    expect(segments("  // 注")).toEqual([["  ", "escape"], ["// 注", "comment"]]);
    expect(segments("  ")).toEqual([["  ", "escape"]]);
  });
  it("Kangxi heading color comes from semantic classification", () => {
    for (const line of ["#康熙字典", "#*子集上", "#*丑集中", "#**一部"])
      expect(segments(line)).toEqual([[line, "heading"]]);
    expect(segments("#甲乙")).toEqual([["#甲乙", "strong"]]);
    expect(segments("#**一部// 注")).toEqual([["#**一部", "heading"], ["// 注", "comment"]]);
  });
  it("keeps page markers, separators and comments structural", () => {
    expect(segments("@341")).toEqual([["@341", "keyword"]]);
    expect(segments("@blank")).toEqual([..."@blank"].map((ch) => [ch, "plain"]));
    expect(segments("#")).toEqual([["#", "strong"]]);
    expect(segments("===")).toEqual([["===", "meta"]]);
    expect(segments("// #甲")).toEqual([["// #甲", "comment"]]);
  });
  it("retains cross-line book state through page markers and comments", () => {
    const first = nextGujiToken("【韻", 0);
    expect(first).toMatchObject({ tok: "link", inBookAfter: true });
    expect(nextGujiToken("@2", 0, true).inBookAfter).toBe(true);
    expect(nextGujiToken("// 註", 0, true).inBookAfter).toBe(true);
    expect(nextGujiToken("會", 0, true)).toMatchObject({ tok: "link", inBookAfter: true });
    expect(nextGujiToken("補】古文", 0, true)).toMatchObject({ next: 2, tok: "link", inBookAfter: false });
    expect(segments("史記儒】續")).toEqual([["史記儒】", "link"], ["續", "plain"]]);
  });
  it("colors 〔書名〕 exactly like 【書名】, including the orphan closing bracket", () => {
    // 站点转录对黑框标签的另一种写法（@622 凶条 〔徐曰〕〔疏〕〔註〕）；分段边界与配色相同，只有括号字符本身不同
    const kinds = (line: string): Array<[string, string]> =>
      segments(line).map(([text, kind]) => [text.replace(/[〔〕]/g, (m) => (m === "〔" ? "【" : "】")), kind]);
    for (const line of ["#甲【書】乙", "史記儒】續", "甲【乙【丙】丁"])
      expect(kinds(line.replace(/[【】]/g, (m) => (m === "【" ? "〔" : "〕")))).toEqual(segments(line));
    // 行首孤儿闭括号：其前的文字仍是延续段（普通文字按码点逐字分段，便于光标回放）
    expect(segments("疏〕謂咎惡")).toEqual([["疏〕", "link"], ...[..."謂咎惡"].map((ch) => [ch, "plain"] as [string, string])]);
    expect(nextGujiToken("補〕古文", 0, true)).toMatchObject({ next: 2, tok: "link", inBookAfter: false });
  });
  it("colors • and ・ interval dots as punctuation outside book titles, like ·", () => {
    for (const dot of ["·", "•", "・"])
      expect(segments(`甲${dot}乙`)).toEqual([["甲", "plain"], [dot, "comment"], ["乙", "plain"]]);
  });
  it("colors the site's ── dash as punctuation like ，", () => {
    expect(segments("音臺──台背")).toEqual([["音", "plain"], ["臺", "plain"], ["──", "comment"], ["台", "plain"], ["背", "plain"]]);
  });
  it("colors the site's ； semicolon as punctuation like ，", () => {
    expect(segments("甲；乙")).toEqual([["甲", "plain"], ["；", "comment"], ["乙", "plain"]]);
  });
  it("colors the site's , half-width comma as punctuation like ，", () => {
    expect(segments("芮,無")).toEqual([["芮", "plain"], [",", "comment"], ["無", "plain"]]);
  });
  it("book style does not cancel large type after the closing bracket", () => {
    expect(segments("#甲【書】乙")).toEqual([["#甲", "strong"], ["【書】", "link"], ["乙", "strong"]]);
  });
  it("advances by full codepoints from every token boundary", () => {
    const line = "#𠀀*【𠁿】甲";
    for (let pos = 0; pos < line.length;) {
      const t = nextGujiToken(line, pos);
      expect(t.next).toBeGreaterThan(pos);
      expect(/^[\uDC00-\uDFFF]/.test(line.slice(t.next))).toBe(false);
      pos = t.next;
    }
  });
});
