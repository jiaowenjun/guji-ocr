// 页首续文：要不要提示、提示文案、补入位置。判定本身与 330 个初校页界的回放在
// tools/tests/test_head_continuation.py。
import { describe, expect, it } from "vitest";
import { headNotice, headNoticeText, planHeadInsertion, type HeadContinuation } from "../src/components/dataset/head-continuation";

const missing: HeadContinuation = {
  state: "missing", evidence: "ocr", host: "修", host_page: 467, page: 468, offset: 181, rest_chars: 181,
  missing: "唐韻息流切集韻韻會正韻思留切",
  insert_before: ["【唐韻】息流切【集韻】【韻會】【正韻】思留切，𠀤音羞。", "又姓。漢屯騎校尉修炳。"], prepend: "",
};

describe("页首续文：要不要提示", () => {
  it("缺了字才提示；原图说这段不在本页页首的（against）不提示", () => {
    expect(headNotice(missing)).toBe(missing);
    expect(headNotice({ ...missing, evidence: "none" })).toEqual({ ...missing, evidence: "none" });
    expect(headNotice({ ...missing, evidence: "against" })).toBeNull();
  });

  it("不缺字的几种结果都不提示；缺 0 字也不提示", () => {
    for (const state of ["ok", "none", "unknown"] as const) expect(headNotice({ ...missing, state })).toBeNull();
    expect(headNotice(undefined)).toBeNull();
    expect(headNotice({ ...missing, offset: 0 })).toBeNull();
    expect(headNotice({ state: "missing", evidence: "ocr", offset: 5 })).not.toBeNull();
  });
});

describe("页首续文：提示文案", () => {
  it("整段没排入、部分缺、宿主在更早的页、原图证据", () => {
    expect(headNoticeText(missing)).toEqual({
      title: "页首缺上一页「修」的续文 181 字",
      detail: "本页原图开头读到了这段字",
    });
    expect(headNoticeText({ ...missing, evidence: "none" }).detail).toBe("本页 OCR 没能确认，请对照原图");
    expect(headNoticeText({ ...missing, state: "partial", offset: 31 }).title).toBe("页首缺上一页「修」续文的前 31 字");
    expect(headNoticeText({ ...missing, state: "partial", offset: 31, host_page: 333 }).title)
      .toBe("页首缺@333「修」续文的前 31 字");
    expect(headNoticeText({ ...missing, host: undefined, host_page: undefined }).title).toBe("页首缺上一页的续文 181 字");
  });
});

describe("页首续文：补入位置与文本", () => {
  it("整段：排在 @页码 行之后、第一个内容行之前，一段一行、行间空一行", () => {
    const plan = planHeadInsertion("@468\n\n#俯\n【唐韻】匪甫切\n", missing)!;
    expect(plan.from).toBe("@468\n\n".length);
    expect(plan.insert).toBe(`${missing.insert_before![0]}\n\n${missing.insert_before![1]}\n\n`);
    expect(plan.op).toEqual({ from: plan.from, to: plan.from, insert: plan.insert });
  });

  it("部分缺：半行接在本页首行行首；整行排在它前面", () => {
    const partial: HeadContinuation = {
      state: "partial", offset: 31, rest_chars: 641, insert_before: ["前一段。"], prepend: "【釋文】傳，直專反。",
    };
    const doc = "@505\n\n傳說往古之事也。\n#傅\n";
    const plan = planHeadInsertion(doc, partial)!;
    expect(plan.from).toBe(doc.indexOf("傳說"));
    expect(plan.insert).toBe("前一段。\n\n【釋文】傳，直專反。");
    const half = planHeadInsertion(doc, { ...partial, insert_before: [] })!;
    expect(half.insert).toBe("【釋文】傳，直專反。");
  });

  it("空行、注释行、页码行与分隔线不算内容", () => {
    const doc = "@468\n\n// 站点伴随字形：确认后删除本行\n\n===\n\n#俯\n正文\n";
    expect(planHeadInsertion(doc, missing)?.from).toBe(doc.indexOf("#俯"));
    expect(planHeadInsertion("@468\n\n", missing)).toBeNull();
  });

  it("没有以 @页码 行开头、或没有可补的原文时不补", () => {
    expect(planHeadInsertion("#俯\n正文\n", missing)).toBeNull();
    expect(planHeadInsertion("@468\n\n#俯\n", { ...missing, insert_before: [], prepend: "" })).toBeNull();
    expect(planHeadInsertion("@468\n\n#俯\n", { ...missing, insert_before: ["", " \n"], prepend: "" })).toBeNull();
  });
});
