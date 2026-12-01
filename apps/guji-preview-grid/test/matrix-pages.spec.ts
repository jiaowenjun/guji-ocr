// @vitest-environment jsdom
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MatrixPages } from "../src/components/matrix/MatrixPages";
import { foldedDocument as gj2ir } from "./helpers/folded-document";
import { layout3 } from "../src/ir/layout3";
import { getPageFrame } from "../src/ir/page-frame";
import { KANGXI_LAYOUT } from "../src/datasets/kangxi";
import { thickFrame } from "../src/components/dataset/thick-frame";
import type { IRLayoutConfig } from "../src/ir/layout-config";

function render(source: string, cells = true, config?: IRLayoutConfig) {
  const doc = gj2ir(source);
  if (config) doc.meta.layout = config;
  const root = document.createElement("div");
  root.innerHTML = renderToStaticMarkup(createElement(MatrixPages, {
    pages: layout3(doc), overlays: doc.overlays, cells,
  }));
  return root;
}

function expectFullPage(root: HTMLElement) {
  const grid = root.querySelector<HTMLElement>(".m-lines")!;
  expect(grid.style.gridTemplateColumns).toBe("repeat(16, calc(var(--guji-unit) * 1))");
  expect(grid.style.gridTemplateRows).toBe("repeat(24, calc(var(--guji-unit-v, var(--guji-default-unit-v)) * 1))");
}

describe("整页字格版框（含历史显式骨架的异常布局）", () => {
  it("每页纸张各自拥有页码和外观，矩阵内不再放置页码", () => {
    const doc = gj2ir("@1\n\n#甲\n\n@2\n\n#乙\n");
    const root = document.createElement("div");
    root.innerHTML = renderToStaticMarkup(createElement(MatrixPages, {
      pages: layout3(doc),
      paper: { width: 400, minHeight: 600, padding: { top: 50, left: 40, right: 30 }, background: "#dcb68a", unit: 20, unitV: 22 },
    }));
    const papers = [...root.querySelectorAll<HTMLElement>("[data-paper]")];
    expect(papers).toHaveLength(2);
    expect(papers.map((p) => p.querySelector(".page-title")?.textContent)).toEqual(["1", "2"]);
    for (const paper of papers) {
      expect(paper.style.width).toBe("400px");
      expect(paper.style.minHeight).toBe("600px");
      expect(paper.style.paddingTop).toBe("50px");
      expect(paper.style.getPropertyValue("--guji-unit")).toBe("20px");
      expect(paper.querySelector(".m-lines .page-title")).toBeNull();
      // 没给 frame 就不画粗框；内容框外面只有定位用的那一层
      expect(paper.querySelector(".page-frame")).toBeNull();
      expect(paper.querySelector(":scope > .page-body > .m-lines")).not.toBeNull();
    }
  });

  it("版框粗线三条边：竖线在书脑对侧，横线伸到书脑一侧的页面边缘", () => {
    const doc = gj2ir("@540\n\n#甲\n\n@541\n\n#乙\n");
    const padding = { top: 50, left: 40, right: 30 };
    const frame = (page: number) => ({ thickness: 3.5, gap: 4.2, side: page % 2 ? ("left" as const) : ("right" as const) });
    // 两页同一份 layout：竖线在哪侧由 layout.frame 给，这里分别渲染
    const renderPaper = (page: number, lines?: ReturnType<typeof frame>) => {
      const root = document.createElement("div");
      const pages = layout3(doc);
      root.innerHTML = renderToStaticMarkup(createElement(MatrixPages, {
        pages: pages.filter((p) => p.no === page), overlays: doc.overlays,
        paper: { width: 400, minHeight: 600, padding, background: "#dcb68a", unit: 20, unitV: 22, frame: lines },
      }));
      return root;
    };
    // 偶数页（左半叶）：书脑在左，竖线在右；横线向左伸到页面边缘＝左纸边宽
    const even = renderPaper(540, frame(540)).querySelector<HTMLElement>(".page-frame")!;
    expect(even.closest(".page-body")?.querySelector(".m-lines")).not.toBeNull();
    expect(even.getAttribute("data-frame-side")).toBe("right");
    expect(even.getAttribute("aria-hidden")).toBe("true");
    expect(even.style.getPropertyValue("--guji-frame-line")).toBe("3.5px");
    expect(even.style.getPropertyValue("--guji-frame-gap")).toBe("4.2px");
    expect(even.style.getPropertyValue("--guji-frame-edge")).toBe(`${padding.left}px`);
    // 奇数页（右半叶）：书脑在右，竖线在左；横线向右伸到页面边缘＝右纸边宽
    const odd = renderPaper(541, frame(541)).querySelector<HTMLElement>(".page-frame")!;
    expect(odd.getAttribute("data-frame-side")).toBe("left");
    expect(odd.style.getPropertyValue("--guji-frame-edge")).toBe(`${padding.right}px`);
    // 粗框只是画在内容框外的空盒子：不包着内容框
    expect(even.children).toHaveLength(0);
    // 没给书脑就只留白
    expect(even.closest(".page-body")?.querySelector(".page-register")).toBeNull();
  });

  it("书脑栏：贴着内容框在粗框竖线的对侧，栏宽固定；鱼尾贴细竖线一侧高、贴页面边缘一侧矮", () => {
    const doc = gj2ir("@540\n\n#甲\n\n@541\n\n#乙\n");
    const padding = { top: 50, left: 40, right: 30 };
    const register = { width: 36, title: "康熙字典", at: 0.21, lead: 2.8, tall: 16.3, short: 8.8, tail: 3, lowerHeight: 0.537 };
    const renderPaper = (page: number) => {
      const root = document.createElement("div");
      const side = page % 2 ? ("left" as const) : ("right" as const);
      root.innerHTML = renderToStaticMarkup(createElement(MatrixPages, {
        pages: layout3(doc).filter((p) => p.no === page), overlays: doc.overlays,
        paper: { width: 400, minHeight: 600, padding, background: "#dcb68a", unit: 20, unitV: 22, frame: { thickness: 5, gap: 4, side, register } },
      }));
      return root;
    };
    // 偶数页：粗框竖线在右，书脑栏在左，贴着内容框（竖边线共用内容框的）；纸边（40）比栏宽，盒子就是整个栏宽
    const even = renderPaper(540).querySelector<HTMLElement>(".page-register")!;
    expect(even.closest(".page-body")?.querySelector(".m-lines")).not.toBeNull();
    expect(even.getAttribute("data-register-side")).toBe("left");
    expect(even.getAttribute("aria-hidden")).toBe("true");
    expect(even.style.getPropertyValue("--guji-register-width")).toBe("36px");
    // 奇数页：粗框竖线在左，书脑栏在右；纸边只有 30，盒子收到 30，鱼尾仍按 36 画、多出的部分在页面边缘之外被裁掉
    const odd = renderPaper(541).querySelector<HTMLElement>(".page-register")!;
    expect(odd.getAttribute("data-register-side")).toBe("right");
    expect(odd.style.getPropertyValue("--guji-register-width")).toBe("30px");
    expect(odd.querySelector<SVGSVGElement>(".page-fishtail")?.getAttribute("width")).toBe("36");
    // 鱼尾：在栏高 21% 处；黑鱼尾四个角——页面边缘一侧从 lead 到 lead+short，细竖线一侧从 lead 到 lead+tall
    const tail = even.querySelector<SVGSVGElement>(".page-fishtail")!;
    expect(tail.getAttribute("viewBox")).toBe(`0 0 36 ${register.lead + register.tall + register.tail + 1}`);
    expect(tail.getAttribute("width")).toBe("36");
    expect(tail.style.top).toBe("21%");
    expect(tail.querySelectorAll("line")).toHaveLength(2);
    expect(tail.querySelector("polygon")?.getAttribute("points"))
      .toBe(`0,${register.lead} 36,${register.lead} 36,${register.lead + register.tall} 0,${register.lead + register.short}`);
    // 书名：每字一格、从栏顶排起，字格宽 = 栏宽、一半探出页面边缘（靠 css 定位），只露出朝内容框的半边
    const title = even.querySelector<HTMLElement>(".page-register-title")!;
    expect([...title.children].map((c) => c.textContent)).toEqual(["康", "熙", "字", "典"]);
    expect(title.style.getPropertyValue("--guji-register-width")).toBe("36px");
    // 栏里只有鱼尾、书名和页码线（没有下半格文字时，如奇数页）
    expect([...even.children].map((c) => c.getAttribute("class"))).toEqual(["page-fishtail", "page-register-title", "page-register-rule"]);
  });
  it("粗框尺寸跟纸宽走、竖线按页码奇偶定侧；纸宽还没有就不画", () => {
    // 奇数页＝右半叶，书脑在右、竖线在左；偶数页反之（与 scan_source.py 的开表映射同一条规则）
    expect(thickFrame(541, 478)).toEqual({ thickness: (17 / 1904) * 478 + 1, gap: (20 / 1904) * 478 - 1, side: "left" });
    expect(thickFrame(540, 478)).toEqual({ thickness: (17 / 1904) * 478 + 1, gap: (20 / 1904) * 478 - 1, side: "right" });
    expect(thickFrame(1, 478)?.side).toBe("left");
    expect(thickFrame(2, 478)?.side).toBe("right");
    // 比例之外线再加粗 1px、留白再收窄 1px；面板很窄时线宽有下限，粗过内容框的 1px 边线
    // 窄到留白扣掉 1px 会成负数时按 0 算（粗线贴着内容框），不出负值
    expect(thickFrame(540, 50)).toEqual({ thickness: 2, gap: 0, side: "right" });
    expect(thickFrame(540, 100)).toEqual({ thickness: 2, gap: (20 / 1904) * 100 - 1, side: "right" });
    expect(thickFrame(540, 0)).toBeUndefined();
    expect(thickFrame(540, Number.NaN)).toBeUndefined();
  });

  it("书脑下半格：卷名、部首、余画、页码依次竖排，页码压紧叠排，页码下有细横线；总目页只有卷名和页码", () => {
    const doc = gj2ir("@540\n\n#甲\n");
    const base = { thickness: 5, gap: 4, width: 36, title: "康熙字典", at: 0.21, lead: 2.8, tall: 16.3, short: 8.8, tail: 3, lowerHeight: 0.537 };
    const render = (lower?: { juan: string; radical: string | null; strokes: string | null; leaf: string | null }) => {
      const root = document.createElement("div");
      root.innerHTML = renderToStaticMarkup(createElement(MatrixPages, {
        pages: layout3(doc), overlays: doc.overlays,
        paper: { width: 400, minHeight: 600, padding: { top: 50, left: 40, right: 30 }, unit: 20, unitV: 22, frame: { thickness: 5, gap: 4, side: "right", register: { ...base, lower } } },
      }));
      return root;
    };
    // 没给下半格文字：不画文字，但页码线照画（奇数页原书下半格只有线、格内留白）
    const bare = render();
    expect(bare.querySelector(".page-register-lower")).toBeNull();
    expect(bare.querySelectorAll(".page-register-rule")).toHaveLength(1);
    expect(bare.querySelector<HTMLElement>(".page-register-rule")!.style.top).toBe("calc(74.7% + 23.1px)");
    const page = render({ juan: "子集中", radical: "人部", strokes: "十九畫至二十四畫", leaf: "七十一" }).querySelector<HTMLElement>(".page-register-lower")!;
    const rows = [...page.querySelectorAll<HTMLElement>(".page-register-line")].map((l) => [l.dataset.kind, l.dataset.size, l.textContent]);
    expect(rows).toEqual([
      ["juan", "text", "子集中"],
      ["radical", "text", "人部"],
      ["strokes", "text", "十九畫至二十四畫"],
      ["leaf", "number", "七十一"],
    ]);
    // 页码各字叠排压紧：三个字压到 0.6，每字 0.42 个列宽（36 × 0.7 × 0.6 = 15.12px）
    const leafSeg = page.querySelector<HTMLElement>('.page-register-line[data-kind="leaf"] .page-register-segment')!;
    expect(leafSeg.style.getPropertyValue("--guji-stack-n")).toBe("3");
    expect(leafSeg.style.getPropertyValue("--guji-squash")).toBe("0.6");
    expect(leafSeg.style.getPropertyValue("--guji-pitch")).toBe("15.12px");
    expect(leafSeg.querySelectorAll("span")).toHaveLength(3);
    // 一个字不压、两个字压到 0.8、四个字仍压到 0.6
    const squashOf = (leaf: string) => render({ juan: "子集上", radical: "一部", strokes: null, leaf })
      .querySelector<HTMLElement>('.page-register-line[data-kind="leaf"] .page-register-segment')!.style.getPropertyValue("--guji-squash");
    expect([squashOf("一"), squashOf("十一"), squashOf("一百零一")]).toEqual(["1", "0.8", "0.6"]);
    // 普通行每字格高 0.8 个列宽、不压
    expect(page.querySelector<HTMLElement>('.page-register-line[data-kind="juan"] .page-register-segment')!.style.getPropertyValue("--guji-pitch")).toBe("28.8px");
    expect(page.querySelector<HTMLElement>('.page-register-line[data-kind="radical"] .page-register-segment')!.style.getPropertyValue("--guji-squash")).toBe("1");
    // 高度固定为栏高的 53.7%（原书页码线的位置），四行 space-between；页码线紧贴这段的底边
    expect(page.style.height).toBe("53.7%");
    // 页码线只有一条，紧贴下半格底边（鱼尾块高 2.8 + 16.3 + 3 + 1 = 23.1px；React 会把 calc 合并成 74.7% + 23.1px）
    expect(page.parentElement!.querySelectorAll(".page-register-rule")).toHaveLength(1);
    expect(page.parentElement!.querySelector<HTMLElement>(".page-register-rule")!.style.top).toBe("calc(74.7% + 23.1px)");
    expect(page.getAttribute("data-mulu")).toBeNull();
    // 余画靠的是待确定的圈注预览：余画那一行带 data-pending（待确定样式），别的不带；确认后不带
    const pendingLine = render({ juan: "子集中", radical: "人部", strokes: "八畫", leaf: "六十", strokesPending: true })
      .querySelector<HTMLElement>('.page-register-line[data-kind="strokes"]')!;
    expect(pendingLine.getAttribute("data-pending")).toBe("");
    expect(render({ juan: "子集中", radical: "人部", strokes: "八畫", leaf: "六十" }).querySelector('[data-pending]')).toBeNull();
    // 两组并列的余画：空格是两组之间的留白（两个 segment），字号与卷名相同；4 个字不算长，格高照常 0.8
    const two = render({ juan: "子集下", radical: "厶部", strokes: "一畫 二畫", leaf: "一百零一" });
    expect(two.querySelector('.page-register-line[data-kind="strokes"]')?.getAttribute("data-size")).toBe("text");
    expect(two.querySelectorAll('.page-register-line[data-kind="strokes"] .page-register-segment')).toHaveLength(2);
    expect(two.querySelector<HTMLElement>('.page-register-line[data-kind="leaf"] .page-register-segment')!.style.getPropertyValue("--guji-stack-n")).toBe("4");
    expect(two.querySelector<HTMLElement>('.page-register-line[data-kind="strokes"] .page-register-segment')!.style.getPropertyValue("--guji-pitch")).toBe("28.8px");
    // 余画超过 7 个字排紧凑：先只缩字距、不压字形——8 个字以整行 5.2 格为目标，格高 0.65 格；
    // 7 个字不算长
    const pitchOf = (strokes: string) => render({ juan: "寅集中", radical: "巾部", strokes, leaf: "二十一" })
      .querySelector<HTMLElement>('.page-register-line[data-kind="strokes"] .page-register-segment')!.style;
    expect([pitchOf("九畫至二十四畫").getPropertyValue("--guji-pitch"), pitchOf("九畫至二十四畫").getPropertyValue("--guji-squash")]).toEqual(["28.8px", "1"]);
    const long = pitchOf("十六畫至二十一畫");
    expect([long.getPropertyValue("--guji-pitch"), long.getPropertyValue("--guji-squash"), long.getPropertyValue("--guji-line-height")]).toEqual(["23.4px", "1", "23.4px"]);
    // 字数多到最小格高（0.62）才放得下整行目标时：格高停在 0.62，仍不压；再多（11 个字以上）才略压到 0.8
    const nine = pitchOf("二十一畫至二十九畫");
    expect([nine.getPropertyValue("--guji-pitch"), nine.getPropertyValue("--guji-squash")]).toEqual(["22.32px", "1"]);
    const eleven = pitchOf("二十一畫至二十九畫增字");
    expect([eleven.getPropertyValue("--guji-pitch"), eleven.getPropertyValue("--guji-squash"), eleven.getPropertyValue("--guji-line-height")]).toEqual(["17.856px", "0.8", "22.32px"]);
    // 总目页：只有卷名和页码，带 data-mulu
    const mulu = render({ juan: "丑集上", radical: null, strokes: null, leaf: "一" }).querySelector<HTMLElement>(".page-register-lower")!;
    expect([...mulu.querySelectorAll(".page-register-line")].map((l) => l.dataset.kind)).toEqual(["juan", "leaf"]);
    expect(mulu.getAttribute("data-mulu")).toBe("");
    // 只有部首自身的叶：没有余画，页码照画
    expect([...render({ juan: "子集上", radical: "一部", strokes: null, leaf: "一" }).querySelectorAll(".page-register-line")].map((l) => l.dataset.kind)).toEqual(["juan", "radical", "leaf"]);
  });

  it("书脑栏宽固定为小列列宽，与纸边无关；不给列宽就不画书脑", () => {
    // 原图像素 → 显示像素（与实现同一个算式，免得浮点末位对不上）
    const px = (n: number) => (n / 1904) * 478;
    expect(thickFrame(540, 478, 23.6)?.register).toEqual({ width: 23.6, title: "康熙字典", at: 0.21, lead: px(11), tall: px(65), short: px(35), tail: px(12), lowerHeight: 0.537 });
    expect(thickFrame(541, 478, 30)?.register?.width).toBe(30);
    // 不给列宽（没有原图可比对的场合）：只画粗框
    expect(thickFrame(540, 478)?.register).toBeUndefined();
    expect(thickFrame(540, 478)?.side).toBe("right");
  });
  it.each(["@1\n", "@1\n\n\n", "@1\n\n// 空页\n"])("空页也保留 8×12 大字格：%j", (source) => {
    const root = render(source);
    expectFullPage(root);
    expect(root.querySelectorAll(".m-large, .m-cell")).toHaveLength(0);
    expect(root.querySelector(".m-layout-warning")).toBeNull();
  });

  it("短页保持字格大小，正文与书名框一起靠右，缺列留在左侧", () => {
    const root = render("@1\n\n#甲\n【乙丙】\n丁戊\n\n#己\n");
    expectFullPage(root);
    const bands = [...root.querySelectorAll<HTMLElement>(".m-band")];
    expect(root.querySelector(".m-layout-warning")).toBeNull();
    expect(bands.map((band) => band.style.gridColumn)).toEqual(["15 / span 2", "13 / span 2"]);
    expect(bands[0].querySelector<HTMLElement>(".m-large")!.style.gridRow).toBe("1 / span 2");
    const book = root.querySelector<HTMLElement>(".m-book")!;
    expect(book.style.gridColumn).toBe("16 / span 1");
    expect(book.style.gridRow).toBe("3 / span 2");
    expect(book.classList.contains("m-flush-r")).toBe(true);
    // 左侧仍有空白列时，最后一条正文列的界栏不能被当作版框左线省略。
    expect(root.querySelector(".m-band-last")).toBeNull();
  });

  it("八列都很短时仍保留全页高度，框左缘不重复画界栏", () => {
    const root = render(`@1\n\n${Array(8).fill("#甲").join("\n\n")}\n`);
    expectFullPage(root);
    const bands = root.querySelectorAll<HTMLElement>(".m-band");
    expect(bands).toHaveLength(8);
    expect(bands[7].style.gridColumn).toBe("1 / span 2");
    expect(bands[7].classList.contains("m-band-last")).toBe(true);
  });

  it("切换只改变格线显隐，不改变版框、内容或书名框位置", () => {
    const source = "@1\n\n#甲\n【乙丙】\n丁戊\n";
    const off = render(source, false);
    const on = render(source, true);
    expectFullPage(off);
    expect(on.innerHTML).toBe(off.innerHTML.replace('data-cells="off"', 'data-cells="on"'));
  });

  it("空页的实线分成 8×12 大格，每格内再用虚线划分 2×2 小格", () => {
    const root = render("@1\n");
    const vertical = [...root.querySelectorAll<HTMLElement>(".m-cell-rule-v")];
    const horizontal = [...root.querySelectorAll<HTMLElement>(".m-cell-rule-h")];
    // 版框提供外四边；每一条内部分隔都锚定对应的正文轨道。
    expect(vertical.map((line) => line.style.gridColumn)).toEqual(
      Array.from({ length: 15 }, (_, i) => `${i + 2} / ${i + 3}`),
    );
    expect(horizontal.map((line) => line.style.gridRow)).toEqual(
      Array.from({ length: 23 }, (_, i) => `${i + 2} / ${i + 3}`),
    );
    expect(vertical.filter((line) => !line.classList.contains("m-cell-rule-minor"))).toHaveLength(7);
    expect(horizontal.filter((line) => !line.classList.contains("m-cell-rule-minor"))).toHaveLength(11);
    for (const [i, line] of [...vertical.entries(), ...horizontal.entries()]) {
      expect(line.classList.contains("m-cell-rule-minor")).toBe(i % 2 === 0);
      expect(line.getAttribute("aria-hidden")).toBe("true");
    }
  });

  it("满版高度仍裁掉第 25 个小字并显示溢出标记", () => {
    const root = render(`@1\n\n${"甲".repeat(25)}\n`);
    expectFullPage(root);
    const run = root.querySelector<HTMLElement>(".m-run")!;
    expect(run.style.gridRow).toBe("1 / span 24");
    expect(run.classList.contains("m-clipped")).toBe(true);
    expect(root.querySelector<HTMLElement>(".m-over-mark")!.style.gridRow).toBe("24");
    // 单条小字居中半格时，底部提示也跟随实际字格。
    expect(root.querySelector<HTMLElement>(".m-over-mark")!.style.transform).toContain("0.5");
  });

  it("第九大列向左溢出，正文和书名框不挤进固定版框", () => {
    const source = `@1\n\n${Array(9).fill("#甲\n【乙丙】\n丁戊").join("\n\n")}\n`;
    const page = layout3(gj2ir(source))[0];
    expect(getPageFrame(page)).toEqual({ cols: 16, rows: 24, colOffset: -2 });
    const root = render(source);
    expectFullPage(root);
    expect(root.querySelector<HTMLElement>(".m-content")!.style.gridTemplateColumns)
      .toBe("repeat(18, calc(var(--guji-unit) * 1))");
    const bands = [...root.querySelectorAll<HTMLElement>(".m-band")];
    expect(bands).toHaveLength(9);
    expect(bands[0].style.gridColumn).toBe("17 / span 2");
    expect(bands[7].classList.contains("m-band-last")).toBe(true);
    expect(bands[8].style.gridColumn).toBe("1 / span 2");
    expect(root.querySelector<HTMLElement>(".m-book")!.style.gridColumn).toBe("18 / span 1");
    expect(root.querySelector(".m-over-left")!.getAttribute("aria-label")).toContain("2 个小列已隐藏");
    expect(root.querySelector(".m-over-mark")).toBeNull();
  });

  it("异常三小列导致半个大列越界时仍保留完整轨道与书名框", () => {
    const source = `@1\n\n${Array(7).fill("#甲").join("\n\n")}\n\n【乙丙】\n丁戊\n己庚\n`;
    const page = layout3(gj2ir(source))[0];
    expect(getPageFrame(page)).toEqual({ cols: 16, rows: 24, colOffset: -1 });
    const root = render(source);
    expectFullPage(root);
    expect(root.querySelector<HTMLElement>(".m-content")!.style.gridTemplateColumns)
      .toBe("repeat(17, calc(var(--guji-unit) * 1))");
    expect(root.querySelector<HTMLElement>(".m-book")!.style.gridColumn).toBe("3 / span 1");
    expect(root.querySelector(".m-over-left")!.getAttribute("aria-label")).toContain("1 个小列已隐藏");
  });

  it("左右与上下溢出同时出现，修正后提示一起消失", () => {
    const source = `@1\n\n【${"甲".repeat(25)}】\n${"乙".repeat(24)}\n\n${Array(8).fill("#丙").join("\n\n")}\n`;
    const root = render(source);
    expectFullPage(root);
    expect(root.querySelector(".m-over-left")).not.toBeNull();
    expect(root.querySelectorAll(".m-over-mark")).toHaveLength(1);
    expect(root.querySelector<HTMLElement>(".m-book")!.style.gridRow).toBe("1 / span 24");
    const fixed = render(source.replace("甲".repeat(25), "甲".repeat(24)).replace(/\n\n#丙\n$/, "\n"));
    expectFullPage(fixed);
    expect(fixed.querySelector(".m-over-left, .m-over-mark, .m-layout-warning")).toBeNull();
  });

  it("整项在下边界外时隐藏，大字跨边界时只显示剩余半格", () => {
    const root = render(`@1\n\n${"甲".repeat(23)}\n#乙丙\n`);
    expectFullPage(root);
    const glyphs = root.querySelectorAll<HTMLElement>(".m-large");
    expect(glyphs).toHaveLength(1);
    expect(glyphs[0].textContent).toBe("乙");
    expect(glyphs[0].style.gridRow).toBe("24 / span 1");
    expect(glyphs[0].classList.contains("m-clipped")).toBe(true);
    expect(root.querySelectorAll(".m-over-mark")).toHaveLength(2);
  });

  it("显式关闭固定页宽时仍按配置显示所有列", () => {
    const source = `@1\n\n${Array(9).fill("#甲").join("\n\n")}\n`;
    const root = render(source, true, { ...KANGXI_LAYOUT, expectedBands: null });
    expect(root.querySelector<HTMLElement>(".m-lines")!.style.gridTemplateColumns)
      .toBe("repeat(18, calc(var(--guji-unit) * 1))");
    expect(root.querySelector(".m-over-left, .m-layout-warning")).toBeNull();
  });
});

describe("带圈合字的环内纵向压缩", () => {
  function squash(source: string) {
    const stack = render(source).querySelector<HTMLElement>(".m-ring .stack");
    return stack && { text: stack.textContent, squash: Number(stack.style.getPropertyValue("--guji-stack")) };
  }
  it("按字数均分同一环高：两字各半、三字各三分之一，单字不堆叠", () => {
    expect(squash("@1\n\n#(十一)甲\n")).toEqual({ text: "十一", squash: 0.5 });
    // @540：二十一/二十二/二十四 三字合字，压缩比不再写死 0.5（否则末字戳出圆环）
    expect(squash("@1\n\n#(二十一)𠑪\n")).toEqual({ text: "二十一", squash: 1 / 3 });
    expect(squash("@1\n\n#(二十四)(增)㒪\n")).toEqual({ text: "二十四", squash: 1 / 3 });
    expect(squash("@1\n\n#(增)甲\n")).toBeNull();
  });
});
