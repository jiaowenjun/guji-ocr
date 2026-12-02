import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, it, expect } from "vitest";
import { importLegacyKangxiDocument, parseKangxiDocument } from "../src/datasets/kangxi";
import { foldedDocument as gj2ir } from "./helpers/folded-document";
import { irPageToText, irToText } from "../src/ir/text";
import { layout3, planLayoutBand } from "../src/ir/layout3";
import { KANGXI_LAYOUT } from "../src/datasets/kangxi";
import { diagnoseLayout } from "../src/ir/layout-diagnostics";
import { indexLayout, projectBooks, locateCell } from "../src/ir/projection";
import { compileProfile } from "../src/ir/profile";
import { GUJI_PROFILE } from "../src/ir/types";
import { split } from "../src/parser/split-line";
import rules from "../src/semantics/kangxi-rules.json";
import { visibleLayout } from "./helpers/visible-layout";
import { getPageFrame } from "../src/ir/page-frame";
import { nextGujiToken } from "../src/components/editor/guji-language";
import { MatrixPages } from "../src/components/matrix/MatrixPages";
import type { IRBookOverlay, IRDocument } from "../src/ir/types";
import migrationBaseline from "./fixtures/gj2-migration-baseline.json";
const root = new URL("../../../", import.meta.url);
const read = (path: string) => readFileSync(new URL(path, root), "utf8");

describe("document profile and provenance", () => {
  it("shares ordered normalization with layout, TXT and Python, including repeated patterns", () => {
    const doc = gj2ir("@1\n\n𠀀甲，乙甲\n");
    doc.meta.profile = { stripPunct: ["，"], normalize: [["𠀀甲", "丁"], ["乙", "甲"], ["甲", "戊己"], ["戊己", "庚"]] };
    const run = layout3(doc)[0].bands[0].items.find((item) => item.kind === "run")!;
    expect(run.cells).toEqual(["丁", "庚", "庚"]);
    expect(run.rawRanges).toEqual([[0, 2], [3, 4], [4, 5]]);
    expect(irToText(doc)).toBe("丁庚庚\n");
    expect(irPageToText(doc.pages[0], doc.meta.profile)).toBe(irToText(doc));
    const py = `import sys,runpy,tempfile\nfrom pathlib import Path\nfn=runpy.run_path(sys.argv[1])['ir_reference']\nwith tempfile.TemporaryDirectory() as d:\n p=Path(d)/'doc.json'\n p.write_text(sys.stdin.read())\n sys.stdout.write(fn(p))`;
    expect(execFileSync("python3", ["-I", "-c", py, fileURLToPath(new URL("datasets/kangxi-gold/scripts/eval_cer.py", root))], { input: JSON.stringify(doc), encoding: "utf8" })).toBe(irToText(doc));
    doc.meta.profile.normalize = [["甲", "乙"], ["甲", "丙"]];
    expect(execFileSync("python3", ["-I", "-c", py, fileURLToPath(new URL("datasets/kangxi-gold/scripts/eval_cer.py", root))], { input: JSON.stringify(doc), encoding: "utf8" })).toBe(irToText(doc));
  });
  it("normalizes displayed large glyphs and headings, preserving skeleton text", () => {
    const doc = gj2ir("@1\n\n#〇\n\n#〇\n");
    const before = JSON.stringify(doc.pages);
    expect(layout3(doc).flatMap((p) => p.bands.flatMap((b) => b.items.flatMap((i) => i.kind === "large" ? [i.text] : [])))).toEqual(["○", "○"]);
    expect(JSON.stringify(doc.pages)).toBe(before);
    expect(irToText(doc)).toBe("○\n○\n");
  });
  it("maps expansions/deletions and rejects ambiguous profile rules", () => {
    const clean = compileProfile({ stripPunct: ["，"], normalize: [["甲", "乙丙"], ["丁", ""]] });
    expect(clean("甲，丁𠀀")).toEqual({ cells: ["乙", "丙", "𠀀"], ranges: [[0, 1], [0, 1], [3, 4]] });
    expect(() => compileProfile({ stripPunct: [], normalize: [["", "甲"]] })).toThrow();
    expect(() => compileProfile({ stripPunct: ["甲乙"], normalize: [] })).toThrow();
  });
  it("isolates profiles between parsed documents", () => {
    const a = gj2ir("@1\n\n甲，乙\n");
    a.meta.profile.stripPunct.length = 0;
    expect(irToText(a)).toBe("甲，乙\n");
    expect(irToText(gj2ir("@1\n\n甲，乙\n"))).toBe("甲乙\n");
  });
  it("ignores the site's • interval-dot spelling exactly like · (page 454 book titles)", () => {
    const bullet = parseKangxiDocument("@454\n\n【爾雅•釋詁】公侯，君也。\n");
    const dot = parseKangxiDocument("@454\n\n【爾雅·釋詁】公侯，君也。\n");
    expect(visibleLayout(bullet)).toEqual(visibleLayout(dot));
    expect(visibleLayout(bullet).pages[0].bands.flatMap((b) => b.cells.map((c) => c.text))).not.toContain("•");
  });
  it("ignores the site's ・ interval-dot spelling exactly like · (page 588 唐書・李石傳)", () => {
    const source = "@588\n\n《唐書・李石傳》晉\n君臣以夷\n曠致顛。\n";
    const katakana = parseKangxiDocument(source);
    const dot = parseKangxiDocument(source.replace("・", "·"));
    expect(visibleLayout(katakana)).toEqual(visibleLayout(dot));
    expect(visibleLayout(katakana).pages[0].bands.flatMap((b) => b.cells.map((c) => c.text))).not.toContain("・");
    // 组件输出（字格 DOM）与标准写法逐字节相同：・ 不占格
    const markup = (doc: IRDocument) => renderToStaticMarkup(createElement(MatrixPages, { pages: layout3(doc), overlays: doc.overlays }));
    expect(markup(katakana)).toBe(markup(dot));
  });
  it("ignores the site's ； semicolon exactly like ， (page 622 許容切；)", () => {
    const source = "@622\n\n【唐韻】、【正韻】許容切；\n【集韻】、【韻會】虛容切，𡘋音胷。\n";
    const semicolon = parseKangxiDocument(source);
    const comma = parseKangxiDocument(source.replace("；", "，"));
    expect(visibleLayout(semicolon)).toEqual(visibleLayout(comma));
    expect(visibleLayout(semicolon).pages[0].bands.flatMap((b) => b.cells.map((c) => c.text))).not.toContain("；");
    // 组件输出（字格 DOM）与句读写法逐字节相同：； 不占格；阅读序文本同样不含它
    const markup = (doc: IRDocument) => renderToStaticMarkup(createElement(MatrixPages, { pages: layout3(doc), overlays: doc.overlays }));
    expect(markup(semicolon)).toBe(markup(comma));
    expect(irToText(semicolon)).not.toContain("；");
    // 评测口径同源：eval_cer.py 读 IR 内嵌的 profile，也不把 ； 计入正文
    const py = `import sys,runpy,tempfile\nfrom pathlib import Path\nfn=runpy.run_path(sys.argv[1])['ir_reference']\nwith tempfile.TemporaryDirectory() as d:\n p=Path(d)/'doc.json'\n p.write_text(sys.stdin.read())\n sys.stdout.write(fn(p))`;
    expect(execFileSync("python3", ["-I", "-c", py, fileURLToPath(new URL("datasets/kangxi-gold/scripts/eval_cer.py", root))], { input: JSON.stringify(semicolon), encoding: "utf8" })).toBe(irToText(semicolon));
  });
  it("ignores the site's ── dash exactly like ， (page 803 音臺──台背；原刻该处无字)", () => {
    const source = "@803\n\n來切，音臺──台背，大老也，通作鮐。《詩·大雅》黃耇台背。【箋】台之\n言鮐也。\n";
    const dash = parseKangxiDocument(source);
    // 逐字符换成句读后，版面、字格 DOM 与阅读序文本都逐字相同
    const comma = parseKangxiDocument(source.replace(/─/g, "，"));
    expect(visibleLayout(dash)).toEqual(visibleLayout(comma));
    expect(visibleLayout(dash).pages[0].bands.flatMap((b) => b.cells.map((c) => c.text))).not.toContain("─");
    expect(irToText(dash)).toBe(irToText(comma));
    const markup = (doc: IRDocument) => renderToStaticMarkup(createElement(MatrixPages, { pages: layout3(doc), overlays: doc.overlays }));
    expect(markup(dash)).toBe(markup(comma));
    // 破折号不占格：「音臺」之后紧接「台背」；它不进任何字格的源码区间
    const run = layout3(dash)[0].bands[0].items.find((i) => i.kind === "run")!;
    expect(run.cells.slice(0, 5)).toEqual(["來", "切", "音", "臺", "台"]);
    expect(run.rawRanges.slice(0, 5)).toEqual([[0, 1], [1, 2], [3, 4], [4, 5], [7, 8]]);
  });
  it("ignores the site's , half-width comma exactly like ， (page 2014 芮,無；原刻该处无字)", () => {
    const source = "@2014\n\n【史記·蘇秦傳】革抉㕹芮,無不畢具。\n【註】以革爲決也。\n";
    const half = parseKangxiDocument(source);
    // 逐字符换成句读后，版面、字格 DOM 与阅读序文本都逐字相同
    const comma = parseKangxiDocument(source.replace(",", "，"));
    expect(visibleLayout(half)).toEqual(visibleLayout(comma));
    expect(visibleLayout(half).pages[0].bands.flatMap((b) => b.cells.map((c) => c.text))).not.toContain(",");
    expect(irToText(half)).toBe(irToText(comma));
    const markup = (doc: IRDocument) => renderToStaticMarkup(createElement(MatrixPages, { pages: layout3(doc), overlays: doc.overlays }));
    expect(markup(half)).toBe(markup(comma));
    // 半角逗号不占格：「芮」之后紧接「無」；它不进任何字格的源码区间（芮 [9,10]、無 [11,12]，中间的 , 不属于任何一格）
    const run = layout3(half)[0].bands[0].items.find((i) => i.kind === "run")!;
    const at = run.cells.indexOf("芮");
    expect(run.cells.slice(at, at + 2)).toEqual(["芮", "無"]);
    expect(run.rawRanges.slice(at, at + 2)).toEqual([[9, 10], [11, 12]]);
    // 评测口径同源：eval_cer.py 读 IR 内嵌的 profile，也不把 , 计入正文
    const py = `import sys,runpy,tempfile\nfrom pathlib import Path\nfn=runpy.run_path(sys.argv[1])['ir_reference']\nwith tempfile.TemporaryDirectory() as d:\n p=Path(d)/'doc.json'\n p.write_text(sys.stdin.read())\n sys.stdout.write(fn(p))`;
    expect(execFileSync("python3", ["-I", "-c", py, fileURLToPath(new URL("datasets/kangxi-gold/scripts/eval_cer.py", root))], { input: JSON.stringify(half), encoding: "utf8" })).toBe(irToText(half));
  });
  it("渲染剔除的每个标点，手抄的口径都认得：语义忽略集、split() 兼容视图、编辑器标点着色、Python 匹配口径", () => {
    // normalize 里折成句读的写法（, → ，）渲染上同样剔除，一并核对
    const marks = [...GUJI_PROFILE.stripPunct, ...GUJI_PROFILE.normalize.filter(([, to]) => to === "，").map(([from]) => from)];
    expect(marks).toContain(",");
    expect(marks.length).toBeGreaterThan(5);
    for (const ch of marks) {
      expect(rules.ignored, JSON.stringify(ch)).toContain(ch);
      expect(split(`甲${ch}乙`), JSON.stringify(ch)).toEqual(["甲乙"]);
      expect(nextGujiToken(`甲${ch}乙`, 1), JSON.stringify(ch)).toMatchObject({ next: 2, tok: "comment" });
    }
    // tools/dataset/kangxi_page_tool.py 的 _norm 自述「与 .gj 词法的剔除集一致」
    const py = `import sys,json\nfor p in sys.argv[1:]: sys.path.insert(0,p)\nimport kangxi_page_tool as k\nbad=[ch for ch in json.load(sys.stdin) if k._norm("甲"+ch+"乙")!="甲乙"]\nprint("ok" if not bad else "not stripped: %r" % bad)`;
    const pyArgs = ["-B", "-c", py, fileURLToPath(new URL("tools/dataset", root)), fileURLToPath(new URL("tools/crawl", root))];
    expect(execFileSync("python3", pyArgs, { input: JSON.stringify(marks), encoding: "utf8" }).trim()).toBe("ok");
  });
});

describe("layout plan and configuration", () => {
  it("plans small parallel runs separated by a glyph", () => {
    const doc = gj2ir("@1\n\n甲\n乙\n#丙\n丁\n");
    expect(planLayoutBand(doc.pages[0].bands[0], doc.meta.profile).segments.map((s) => s.kind)).toEqual(["parallel", "glyph", "parallel"]);
    expect(layout3(doc)[0].bands[0].rows).toBe(4);
  });
  it("uses configured glyph size and clipping cap in the rendered grid", () => {
    const doc = gj2ir("@1\n\n#甲\n乙丙丁\n");
    doc.meta.layout = { ...KANGXI_LAYOUT, rowCap: 4, expectedBands: null, largeRows: 3, largeCols: 3, smallColumnsPerBand: 3 };
    const pages = layout3(doc);
    expect(pages[0].bands[0]).toMatchObject({ cols: 3, rows: 6 });
    expect(pages[0].diagnostics.map((d) => d.code)).toEqual(["overflow"]);
    const markup = renderToStaticMarkup(createElement(MatrixPages, { pages }));
    expect(markup).toContain("repeat(4,");
    expect(markup).toContain("grid-row:1 / span 3;grid-column:1 / span 3");
    expect(markup).toContain("底部 2 格已隐藏");
    doc.meta.layout.rowCap = 0;
    expect(() => layout3(doc)).toThrow("rowCap");
  });
  it("detects overlaps of centered half-cell runs", () => {
    const page = layout3(gj2ir("@1\n\n甲乙\n"))[0];
    page.bands[0].items.push({ ...page.bands[0].items[0] });
    expect(diagnoseLayout(page).some((d) => d.code === "overlap" && d.severity === "error")).toBe(true);
  });
  it("diagnoses a three-column group without changing its contents", () => {
    const doc = gj2ir("@1\n\n甲\n乙\n丙\n");
    const page = layout3(doc)[0];
    expect(page.diagnostics.map((d) => d.code)).toEqual(["band-width"]);
    expect(page.totalCols).toBe(3);
    expect(irToText(doc)).toBe("甲乙丙\n");
  });
  it("treats the removed blank directive as ordinary text", () => {
    const source = "@1\n\n@blank\n\n甲乙\n";
    const doc = gj2ir(source);
    expect(irToText(doc)).toBe("@blank\n甲乙\n");
    expect(nextGujiToken("@blank", 0)).toMatchObject({ tok: null });
    expect(nextGujiToken("@blank", 0, true)).toMatchObject({ tok: "link", inBookAfter: true });
    expect(layout3(doc)[0].diagnostics).toEqual([]);
    expect(irToText(gj2ir("@1\n\n正文@blank\n"))).toContain("正文@blank");
  });
  it("allows automatic page padding but still diagnoses excess columns", () => {
    for (const count of [0, 1, 4, 8]) {
      const page = layout3(gj2ir(`@1\n\n${Array(count).fill("#甲").join("\n\n")}\n`))[0];
      expect(page.bands).toHaveLength(count);
      expect(getPageFrame(page)).toMatchObject({ cols: 16, rows: 24 });
      expect(page.diagnostics).toEqual([]);
    }
    const source = `@1\n\n${Array(9).fill("#甲").join("\n\n")}\n`;
    expect(layout3(gj2ir(source))[0].diagnostics.map((d) => d.code)).toEqual(["band-count", "page-width"]);
  });
});

describe("overlay projection", () => {
  it("locates contracted, expanded and stripped codepoints from the same ranges used by book frames", () => {
    const doc = gj2ir("@1\n\n【甲乙，丙丁】戊\n");
    doc.meta.profile = { stripPunct: ["，"], normalize: [["甲乙", "合"], ["丙", "左右"], ["丁", ""]] };
    const pages = layout3(doc);
    const index = indexLayout(pages);
    const lineId = doc.pages[0].bands[0].lines[0].id;
    const cell = (cp: number) => {
      const hit = locateCell(index, lineId, cp);
      return hit ? { text: hit.item.cells[hit.index], index: hit.index } : null;
    };
    expect(cell(-1)).toBeNull();
    expect(cell(0)).toEqual({ text: "合", index: 0 });
    expect(cell(1)).toEqual({ text: "合", index: 0 }); // 收缩范围内部
    expect(cell(2)).toEqual({ text: "合", index: 0 }); // 标点回退
    expect(cell(3)).toEqual({ text: "右", index: 2 }); // 展开时取最后一个同起点字格
    expect(cell(4)).toEqual({ text: "右", index: 2 }); // 被删除的字符回退
    expect(cell(5)).toEqual({ text: "戊", index: 3 });
    expect(projectBooks(pages, doc.overlays, index).get(pages[0])).toMatchObject([
      { rowStart: 0, rowEnd: 3, openTop: false, openBottom: false },
    ]);
  });

  it("opens cross-page seams with opaque IDs and partial page rendering", () => {
    const doc = gj2ir("@1\n\n【史\n\n@2\n\n記】文\n");
    const book = doc.overlays.find((o): o is IRBookOverlay => o.kind === "book-title")!;
    expect(book.spans).toHaveLength(2);
    doc.pages.forEach((p, i) => {
      p.bands[0].id = `opaque-band-${i}`;
      book.spans[i].line = p.bands[0].lines[0].id = `arbitrary-line-${i}`;
    });
    const pages = layout3(doc);
    const boxes = projectBooks(pages, doc.overlays);
    expect(boxes.get(pages[0])![0]).toMatchObject({ openTop: false, openBottom: true });
    expect(boxes.get(pages[1])![0]).toMatchObject({ openTop: true, openBottom: false });
    for (const page of pages) expect(projectBooks([page], doc.overlays).get(page)).toEqual(boxes.get(page));
    const markup = renderToStaticMarkup(createElement(MatrixPages, { pages, overlays: doc.overlays }));
    expect(markup).toContain("m-book open-bottom");
    expect(markup).toContain("m-book open-top");
  });
  it("projects books over large glyphs without changing type or geometry", () => {
    const doc = gj2ir("@1\n\n#甲【乙丙】丁\n【小書】釋義\n");
    const pages = layout3(doc);
    expect(projectBooks(pages, doc.overlays).get(pages[0])).toMatchObject([
      { rowStart: 2, rowEnd: 6, cols: 2, openTop: false, openBottom: false },
      { rowStart: 8, rowEnd: 10 },
    ]);
    const line = doc.pages[0].bands[0].lines[1];
    expect(locateCell(indexLayout(pages), line.id, 3)?.item.cells).toEqual(["小", "書", "釋", "義"]);
    const markup = renderToStaticMarkup(createElement(MatrixPages, { pages, overlays: doc.overlays }));
    expect(markup).toContain("grid-column:1 / span 2");
  });
  it("intersects contracted source ranges and skips punctuation-only frames", () => {
    const doc = gj2ir("@1\n\n甲乙\n，\n丙\n");
    doc.meta.profile.normalize = [["甲乙", "丁"]];
    const lines = doc.pages[0].bands[0].lines;
    doc.overlays = [{ id: "book", kind: "book-title", spans: [{ line: lines[0].id, range: [1, 2] }, { line: lines[1].id, range: [0, 1] }], openedHere: true, closed: true }];
    const pages = layout3(doc);
    expect(projectBooks(pages, doc.overlays).get(pages[0])).toMatchObject([{ rowStart: 0, rowEnd: 1, openTop: false, openBottom: false }]);
  });
});

it("preserves the 45 migrated IR/TXT exports within the full page frame", () => {
  const manifest = JSON.parse(read("datasets/kangxi-gold/manifest.json"));
  const widthCandidates: number[] = [];
  // New pages may be undergoing correction and have no saved exports yet.
  // This contract covers the fixed migration corpus, not the live draft queue.
  const migrated = migrationBaseline.filter((row) => row.file.startsWith("datasets/kangxi-gold/annotations/"));
  expect(migrated).toHaveLength(45);
  for (const row of migrated) {
    const pageNo = Number(/(\d+)\.gj$/.exec(row.file)![1]);
    const entry = manifest.pages.find((p: { page: number }) => p.page === pageNo);
    expect(entry, `manifest @${pageNo}`).toBeDefined();
    const base = `datasets/kangxi-gold/annotations/${String(entry.page).padStart(4, "0")}`;
    const doc = importLegacyKangxiDocument(JSON.parse(read(`${base}.json`)));
    expect(JSON.parse(JSON.stringify(doc))).toEqual(doc);
    expect(irToText(doc), `TXT @${entry.page}`).toBe(read(`${base}.txt`));
    const page = layout3(doc)[0];
    expect(page.bands.length).toBeLessThanOrEqual(8);
    expect(getPageFrame(page)).toMatchObject({ cols: 16, rows: 24 });
    if ([318, 320, 322, 325, 327].includes(entry.page))
      expect(page.bands.map((band) => band.rows)).toEqual(Array(8).fill(24));
    if (page.diagnostics.some((d) => d.code === "page-width")) widthCandidates.push(entry.page);
    expect(page.diagnostics.filter((d) => d.code === "overlap" || d.code === "overflow")).toEqual([]);
  }
  expect(widthCandidates).toEqual([]);
});
