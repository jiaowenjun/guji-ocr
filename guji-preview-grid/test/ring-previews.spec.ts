// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resolveRings, ringTitle, type RingHint } from "../src/components/dataset/circled-labels";
import { findMissingStars, hintTitle, type MissingStarHint } from "../src/components/dataset/missing-stars";
import { liftRings, ringInlineHint, ringKey, ringPreview, ringShown, starCells, starPreview, through } from "../src/components/dataset/ring-previews";
import { StarHintedMatrix } from "../src/components/dataset/StarHintedMatrix";
import type { ScanGrid } from "../src/components/dataset/scan-grid";
import { parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";
import { gridFor, ringsFor } from "./helpers/scan-grid-fixture";

const laid = (source: string) => layout3(parseKangxiDocument(source))[0];
/** 用 reference（完整转写）的原图去检查 current 这份转写 */
const find = (current: string, reference: string, labels: Record<number, string | null> = {}) => {
  const doc = parseKangxiDocument(current), ref = parseKangxiDocument(reference);
  const scan: ScanGrid = { ...gridFor(laid(reference)), rings: ringsFor(ref, laid(reference), labels) };
  return resolveRings(doc, laid(current), scan, current);
};
const pendingOf = (current: string, reference: string, labels: Record<number, string | null> = {}) =>
  find(current, reference, labels).filter((hint) => !hint.done);
/** 去掉圈注，字头留一个 #（同一叠里不带 # 的圈注一并去掉） */
const uncircled = (source: string) => source.replace(/#\([^#()\s]+\)?/g, "#").replace(/\([^#()\s]{1,3}\)/g, "");
/** 把未录的圈注都补上之后，渲染图排出来的页面 */
const shownOf = (current: string, pending: readonly RingHint[]) => {
  const preview = ringPreview(current, pending)!;
  const doc = parseKangxiDocument(preview.text);
  const page = layout3(doc)[0];
  return { preview, doc, page, ...ringShown(preview, page, doc) };
};
const larges = (page: ReturnType<typeof laid>, band: number) =>
  page.bands[band].items.filter((item) => item.kind === "large").map((item) => [item.text, item.r]);
/** 用 reference（完整转写）的原图去检查 text 这份转写里缺的 * */
const starsFor = (text: string, reference: string) => {
  const doc = parseKangxiDocument(text);
  return findMissingStars(doc, layout3(doc)[0], gridFor(laid(reference)), text);
};
/** 把缺的 * 补上之后渲染图排出来的页面，连同 * 自己的格 */
const withStars = (text: string, hints: readonly MissingStarHint[]) => {
  const preview = starPreview(text, hints)!;
  const doc = parseKangxiDocument(preview.text);
  const page = layout3(doc)[0];
  return { preview, doc, page, cells: starCells(preview, page, doc) };
};

// 右起第 1 大列：圈注 九、增 叠在字头 甲 上；第 2 大列：圈注 十二 在字头 丁 上
const reference = "@1\n\n#(九)(增)甲\n乙乙乙乙乙乙$\n#(十二)丁\n戊戊戊戊戊戊\n";
const draft = uncircled(reference);
const [nine, zeng, twelve] = pendingOf(draft, reference);

describe("渲染图排的假文本", () => {
  it("没有要补的圈注（都已录、已补了空 #()、找不到落点）时就是当前文本", () => {
    expect(ringPreview(draft, [])).toBeNull();
    expect(ringPreview(draft, [{ ...nine, done: true }])).toBeNull();
    expect(ringPreview(draft, [{ ...nine, open: true }])).toBeNull();
    expect(ringPreview(draft, [{ ...nine, insertAt: null }])).toBeNull();
  });

  it("每个未录的圈注插到它的位置上；同一处叠放的按自上而下，与给的次序无关", () => {
    expect(ringPreview(draft, [twelve, zeng, nine])!.text).toBe(`@1\n\n#(九)#(增)#甲\n乙乙乙乙乙乙$\n#(十二)#丁\n戊戊戊戊戊戊\n`);
    // 下圈已录：九 插在它前面
    const lower = draft.replace("#甲", "#(增)#甲");
    const [top] = pendingOf(lower, reference);
    expect(ringPreview(lower, [top])!.text).toBe(`@1\n\n#(九)#(增)#甲\n乙乙乙乙乙乙$\n#丁\n戊戊戊戊戊戊\n`);
  });

  it("读不出标签的、余画还没查到的：圈里写一个占位字——空的 #() 是 ( ) 两个大字，会占两格", () => {
    const unread = pendingOf(draft, reference, { 0: null });
    expect(unread.map((hint) => [hint.ring.band, hint.insert])).toEqual([[0, "#()"], [0, "#()"], [1, "#(十二)"]]);
    const preview = ringPreview(draft, unread)!;
    expect(preview.text).toContain("#(○)#(○)#甲");
    expect(preview.ghosts.map((ghost) => ghost.hint)).toEqual(unread);
    const withheld = ringPreview(draft, [{ ...nine, withheld: true, insert: "#()" }])!;
    expect(withheld.text).toContain("#(○)#甲");
  });

  it("页尾的圈接在页尾：文本末尾没有换行的先换行", () => {
    const tail = `@1\n\n#甲\n${"乙".repeat(18)}\n${"乙".repeat(18)}\n`;
    const withRing = `${tail}#(十九)\n`;
    const [hint] = pendingOf(tail, withRing);
    expect(ringPreview(tail, [hint])!.text).toBe(withRing);
    const open = tail.trimEnd();
    const [next] = pendingOf(open, withRing);
    expect(next.insert).toBe("\n#(十九)\n");
    expect(ringPreview(open, [next])!.text).toBe(`${open}\n#(十九)\n`);
  });

  it("两套偏移的换算：真实 → 假文本 → 真实一一对应；落在预览圈注里的回到它的插入位置", () => {
    const preview = ringPreview(draft, hints_all())!;
    for (let pos = 0; pos <= draft.length; pos++) expect(preview.back(preview.at(pos))).toBe(pos);
    // 停在插入点上的光标算在圈注之前；刚过字头的落在补进去的圈注之后
    const head = draft.indexOf("#甲");
    expect(preview.at(head)).toBe(head);
    expect(preview.at(head + 1)).toBe(head + 1 + "#(九)#(增)".length);
    const [top] = preview.ghosts;
    expect(top).toMatchObject({ from: head, at: head, length: "#(九)".length });
    for (let pos = top.at; pos <= top.at + top.length; pos++) expect(preview.back(pos)).toBe(top.from);
    let last = -1;
    for (let pos = 0; pos <= draft.length; pos++) {
      expect(preview.at(pos)).toBeGreaterThanOrEqual(last);
      last = preview.at(pos);
    }
  });
});
const hints_all = () => [nine, zeng, twelve];

describe("圈注预览在渲染图上的格", () => {
  it("各占一个大字格，字头顺次下移；格换算成版框小格（正文靠右），说明照搬", () => {
    const shown = shownOf(draft, [nine, zeng, twelve]);
    // 第 1 大列：九、增 两格，甲 在第 5、6 小行；第 2 大列：十二 一格，丁 在它下面
    expect(larges(shown.page, 0)).toEqual([["九", 0], ["增", 2], ["甲", 4]]);
    expect(larges(shown.page, 1)).toEqual([["十二", 0], ["丁", 2]]);
    // 两条大列共 4 小列，版框 16 列：靠右，右起第 1 大列占第 15、16 列，第 2 大列占第 13、14 列
    expect(shown.page.colStarts).toEqual([2, 0]);
    expect(shown.cells).toEqual([
      { key: ringKey(nine.ring), title: ringTitle(nine), uncertain: false, label: "九", colStart: 14, colEnd: 16, rowStart: 0, rowEnd: 2 },
      { key: ringKey(zeng.ring), title: ringTitle(zeng), uncertain: false, label: "增", colStart: 14, colEnd: 16, rowStart: 2, rowEnd: 4 },
      { key: ringKey(twelve.ring), title: ringTitle(twelve), uncertain: false, label: "十二", colStart: 12, colEnd: 14, rowStart: 0, rowEnd: 2 },
    ]);
    // 只为排版补进去的那三个带圈大字：渲染图不为它们画真实的环
    const circled = shown.doc.overlays.filter((overlay) => overlay.kind === "circle").map((overlay) => overlay.target);
    expect(circled).toHaveLength(3);
    expect(shown.circles).toEqual(new Set(circled));
    // 已录的圈注不在其中：第 1 大列的下圈已录时，留空的只有那儿的 九（第 2 大列的 十二 仍待补）
    const lower = draft.replace("#甲", "#(增)#甲");
    const typed = shownOf(lower, pendingOf(lower, reference));
    expect(larges(typed.page, 0)).toEqual([["九", 0], ["增", 2], ["甲", 4]]);
    expect(typed.cells.map((cell) => cell.label)).toEqual(["九", "十二"]);
    expect(typed.circles.size).toBe(2);
  });

  it("落点拿不准的标出；读不出的、余画还没查到的环里是 ?，占位字各占一格", () => {
    const unread = pendingOf(draft, reference, { 0: null });
    const [first, second] = unread;
    const fuzzy = shownOf(draft, [first, second, { ...twelve, certain: false }]);
    expect(larges(fuzzy.page, 0)).toEqual([["○", 0], ["○", 2], ["甲", 4]]);
    expect(fuzzy.cells.map((cell) => [cell.label, cell.uncertain, cell.rowStart])).toEqual([["?", false, 0], ["?", false, 2], ["十二", true, 0]]);
    const waiting = shownOf(draft, [nine, { ...zeng, withheld: true, insert: "#()" }, twelve]);
    expect(larges(waiting.page, 0)).toEqual([["九", 0], ["○", 2], ["甲", 4]]);
    expect(waiting.cells.map((cell) => cell.label)).toEqual(["九", "?", "十二"]);
  });

  it("页尾的圈排在末列正文之后", () => {
    const tail = `@1\n\n#甲\n${"乙".repeat(12)}\n${"乙".repeat(28)}\n`;
    const [hint] = pendingOf(tail, `${tail}#(十九)\n`);
    expect(larges(laid(tail), 0)).toEqual([["甲", 0]]);
    const shown = shownOf(tail, [hint]);
    // 字头 2 行，两小列各 20 个字占 20 行：正文到第 22 行，圈注正好放在最后两行
    expect(larges(shown.page, 0)).toEqual([["甲", 0], ["十九", 22]]);
    expect(shown.cells.map((cell) => [cell.colStart, cell.rowStart, cell.rowEnd])).toEqual([[14, 22, 24]]);
  });

  it("版框里放不下的不画环：末列排满后，圈注被挤到版框外的第九条大列", () => {
    // 八条大列都已排定；末列的字排到第 23 行（奇数行）时只剩一行，版式不裁大字，整个圈注挪到新的一条大列
    const column = (n: number) => `@1\n\n${"#甲\n乙乙\n$\n".repeat(7)}#丁\n${"乙".repeat(n)}\n`;
    // 页尾的圈（字头在下一页）：对齐怎么得出它不在这里管，只看它补上之后排在哪
    const tailRing = (text: string): RingHint => ({ ...nine, insertAt: text.length, insert: "#(十九)\n", pageEnd: true, certain: true, stack: 0, open: false, done: false });
    const fits = shownOf(column(40), [tailRing(column(40))]);
    expect(fits.page.bands).toHaveLength(8);
    expect(larges(fits.page, 7)).toEqual([["丁", 0], ["十九", 22]]);
    expect(fits.cells.map((cell) => [cell.colStart, cell.colEnd, cell.rowStart, cell.rowEnd])).toEqual([[0, 2, 22, 24]]);
    const pushed = shownOf(column(41), [tailRing(column(41))]);
    expect(pushed.page.bands).toHaveLength(9);
    expect(larges(pushed.page, 8)).toEqual([["十九", 0]]);
    // 那个带圈大字照样只占位，但格在版框外，环不画
    expect(pushed.circles.size).toBe(1);
    expect(pushed.cells).toEqual([]);
  });
});

describe("渲染图的圈注预览（StarHintedMatrix）", () => {
  let container: HTMLDivElement;
  let root: ReturnType<typeof createRoot>;
  const shown = shownOf(draft, [nine, zeng, twelve]);
  const render = (props: Partial<Parameters<typeof StarHintedMatrix>[0]>) => act(async () => root.render(createElement(StarHintedMatrix, {
    pages: [shown.page], overlays: shown.doc.overlays, ghosts: shown.circles, rules: false, starHints: [], onStarHint() {}, onStarDismiss() {},
    starCells: [], ringHints: [nine, zeng, twelve], ringCells: shown.cells, ...props,
  })));
  const buttons = () => [...container.querySelectorAll<HTMLButtonElement>("[data-cell-hint]")];
  const rings = () => [...container.querySelectorAll<HTMLButtonElement>("[data-cell-hint-ring]")];
  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
  });
  afterEach(async () => {
    await act(async () => root.unmount());
    container.remove();
    vi.unstubAllGlobals();
  });

  it("每个预览圈注一个盖在它自己那一格上的环：环里是标签，多字的与合字一样纵向叠放；说明与原图侧的圈相同", async () => {
    await render({});
    expect(rings().map((button) => [button.textContent, button.className, button.dataset.cellHint, button.dataset.cellHintKey])).toEqual([
      ["九", "m-cell-hint m-cell-hint-ring", "certain", ringKey(nine.ring)],
      ["增", "m-cell-hint m-cell-hint-ring", "certain", ringKey(zeng.ring)],
      ["十二", "m-cell-hint m-cell-hint-ring", "certain", ringKey(twelve.ring)],
    ]);
    expect(rings().map((button) => [button.style.gridColumn, button.style.gridRow])).toEqual([["15 / 17", "1 / 3"], ["15 / 17", "3 / 5"], ["13 / 15", "1 / 3"]]);
    expect(rings().map((button) => button.title)).toEqual([nine, zeng, twelve].map(ringTitle));
    expect(rings()[0].querySelector(".m-ring-hint")?.textContent).toBe("九");
    const stack = rings()[2].querySelector<HTMLElement>(".m-ring-hint .stack")!;
    expect(stack.textContent).toBe("十二");
    expect(stack.style.getPropertyValue("--guji-stack")).toBe("0.5");
  });

  it("环所在的那一格：带圈大字只占位、不画环，字头排在它下面", async () => {
    await render({});
    const slots = [...container.querySelectorAll<HTMLElement>(".m-circle-ghost")];
    expect(slots.map((slot) => [slot.children.length, slot.style.gridRow])).toEqual([[0, "1 / span 2"], [0, "3 / span 2"], [0, "1 / span 2"]]);
    expect(container.querySelectorAll(".m-ring")).toHaveLength(0);
    expect([...container.querySelectorAll<HTMLElement>(".m-large")].map((large) => [large.textContent, large.style.gridRow])).toEqual([["甲", "5 / span 2"], ["丁", "3 / span 2"]]);
  });

  it("落点拿不准的、余画还没查到的：浅色虚框；后者环里是 ?", async () => {
    const marks = ringShown(shown.preview, shown.page, shown.doc);
    await render({ ringCells: [
      { ...marks.cells[0], uncertain: true },
      { ...marks.cells[1], uncertain: false, label: "?" },
    ] });
    expect(rings().map((button) => [button.dataset.cellHint, button.className, button.querySelector(".m-ring-hint")?.textContent])).toEqual([
      ["uncertain", "m-cell-hint m-cell-hint-ring m-cell-hint-uncertain", "九"],
      ["certain", "m-cell-hint m-cell-hint-ring", "?"],
    ]);
  });

  it("左键把对应的圈交给 onRingHint，右键交给 onRingDismiss；已录的、已补了空 #() 的没有格", async () => {
    const onRingHint = vi.fn(), onRingDismiss = vi.fn();
    const only = ringShown(shown.preview, shown.page, shown.doc).cells.slice(0, 1);
    await render({ ringCells: only, ringHints: [nine, { ...zeng, done: true }, { ...twelve, open: true }], onRingHint, onRingDismiss });
    expect(rings()).toHaveLength(1);
    await act(async () => rings()[0].click());
    expect(onRingHint.mock.calls).toEqual([[nine]]);
    expect(onRingDismiss).not.toHaveBeenCalled();
    let menuAllowed = true;
    await act(async () => { menuAllowed = rings()[0].dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2 })); });
    expect(menuAllowed).toBe(false);
    expect(onRingDismiss.mock.calls).toEqual([[nine]]);
    expect(onRingHint).toHaveBeenCalledTimes(1);
  });

  it("与缺 * 提示并存：同一个 key 空间里各找各的，点击交给各自的回调", async () => {
    const onStarHint = vi.fn(), onStarDismiss = vi.fn(), onRingHint = vi.fn(), onRingDismiss = vi.fn();
    // 第 1 大列右小列第 8 行（「乙」）前缺一个 *
    const star = { insertAt: draft.indexOf("乙"), certain: true, rangeEnd: draft.indexOf("乙"), count: 1,
      scan: { band: 0, col: 1, row: 8 }, cell: { band: 0, col: 1, row: 8 } } as MissingStarHint;
    const starCell = { key: "0:1:8", title: hintTitle(star), star: 1, colStart: 15, colEnd: 16, rowStart: 8, rowEnd: 9 };
    await render({ starHints: [star], starCells: [starCell], onStarHint, onStarDismiss, ringCells: shown.cells.slice(0, 1), onRingHint, onRingDismiss });
    expect(buttons().map((button) => button.dataset.cellHintKey)).toEqual(["0:1:8", ringKey(nine.ring)]);
    await act(async () => buttons()[0].click());
    await act(async () => buttons()[1].click());
    await act(async () => buttons()[0].dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2 })));
    await act(async () => buttons()[1].dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2 })));
    expect([onStarHint.mock.calls, onRingHint.mock.calls, onStarDismiss.mock.calls, onRingDismiss.mock.calls]).toEqual([[[star]], [[nine]], [[star]], [[nine]]]);
  });

  it("没有圈注预览时渲染图上没有环，也不留空位", async () => {
    await render({ ringCells: [], ringHints: [], ghosts: undefined });
    expect(rings()).toEqual([]);
    expect(container.querySelectorAll(".m-circle-ghost")).toHaveLength(0);
  });
});

describe("缺 * 的预览：补上 * 的假文本", () => {
  // 原图在右小列「又」前有一个分隔圈（空格），转写把它漏了
  const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n";
  const edited = reference.replace("*", "");
  const missing = (text = edited) => starsFor(text, reference);

  it("每个提示在它的落点上补上缺的 *：补完就是原图那份转写；落点不确定的补在候选区间开头（与点击一样）", () => {
    const [hint] = missing();
    expect([hint.insertAt, edited.slice(hint.insertAt, hint.insertAt + 1), hint.certain]).toEqual([edited.indexOf("又"), "又", true]);
    expect(starPreview(edited, [])).toBeNull();
    const preview = starPreview(edited, [hint])!;
    expect(preview.text).toBe(reference);
    expect(preview.spots).toEqual([{ from: hint.insertAt, at: hint.insertAt, length: 1 }]);
    expect(preview.hints).toEqual([hint]);
    expect(starPreview(edited, [{ ...hint, certain: false }])!.text).toBe(reference);
    // 缺两个的补两个
    expect(starPreview(edited, [{ ...hint, count: 2 }])!.text).toBe(edited.replace("又", "**又"));
  });

  it("两套偏移的换算：停在 * 之前的原样、正好停在插入点的算在 * 之前、之后的差一个；落在 * 里的回到插入位置", () => {
    const [hint] = missing();
    const preview = starPreview(edited, [hint])!;
    const at = hint.insertAt;
    expect([preview.at(at - 1), preview.at(at), preview.at(at + 1)]).toEqual([at - 1, at, at + 2]);
    expect([preview.back(at), preview.back(at + 1), preview.back(at + 2)]).toEqual([at, at, at + 1]);
    for (let pos = 0; pos <= edited.length; pos++) expect(preview.back(preview.at(pos))).toBe(pos);
  });

  it("格：* 自己的那一小格（版框第 16 列第 6 行）；连排的几个一并盖住、每格一个 *，分开排的只盖第一个", () => {
    const [hint] = missing();
    expect(hint.cell).toEqual({ band: 0, col: 1, row: 5 });
    const one = withStars(edited, [hint]);
    expect([one.page.colStarts, one.page.totalCols]).toEqual([[0], 2]);   // 短页只有右边一条大列，靠右
    expect(one.cells).toEqual([{ key: "0:1:5", title: hintTitle(hint), uncertain: false, star: 1, colStart: 15, colEnd: 16, rowStart: 5, rowEnd: 6 }]);
    const pair = { ...hint, count: 2 };
    expect(withStars(edited, [pair]).cells).toEqual([{ key: "0:1:5", title: hintTitle(pair), uncertain: false, star: 2, colStart: 15, colEnd: 16, rowStart: 5, rowEnd: 7 }]);
    // 落点拿不准的标出
    expect(withStars(edited, [{ ...hint, certain: false }]).cells[0]).toMatchObject({ uncertain: true, star: 1 });
    // 两个 * 分排在小列的交界上（第一个在右小列末格、第二个在左小列顶格）：不挨着，只盖第一个。
    // 提示怎么对齐出来的不在这里管，只看补上之后排在哪
    const split = "@1\n\n#甲\n" + "乙".repeat(5) + "又" + "乙".repeat(4) + "\n";
    const at = split.indexOf("又");
    const edge: MissingStarHint = { insertAt: at, certain: true, rangeEnd: at, count: 1, scan: { band: 0, col: 1, row: 7 }, cell: { band: 0, col: 1, row: 7 } };
    const edgePair = { ...edge, count: 2 };
    expect(withStars(split, [edgePair]).cells).toEqual([{ key: "0:1:7", title: hintTitle(edgePair), uncertain: false, star: 1, colStart: 15, colEnd: 16, rowStart: 7, rowEnd: 8 }]);
  });

  it("半格居中的一组字横跨两小列各半：* 的格也盖两列各半（居中的标签里不会缺 *，这只是格的换算法）", () => {
    // 10 个格：右小列 乙×5，左小列 * 又 乙 乙 乙——* 排在左小列顶上
    const text = "@1\n\n#甲\n" + "乙".repeat(5) + "又" + "乙".repeat(3) + "\n";
    const at = text.indexOf("又");
    const hint: MissingStarHint = { insertAt: at, certain: true, rangeEnd: at, count: 1, scan: { band: 0, col: 0, row: 2 }, cell: { band: 0, col: 0, row: 2 } };
    const preview = starPreview(text, [hint])!;
    const doc = parseKangxiDocument(preview.text);
    const page = layout3(doc)[0];
    const sourceOf = (item: { lineId: string }, cp: number) => doc.pages[0].bands[0].lines.find((line) => line.id === item.lineId)?.cpSrcs?.[cp];
    const run = page.bands[0].items.find((item) => item.kind === "run" && item.rawRanges.some(([cp]) => sourceOf(item, cp) === preview.spots[0].at));
    if (run?.kind !== "run") throw new Error("* 不在小字条目里");
    expect([run.c, starCells(preview, page, doc).map((cell) => [cell.colStart, cell.colEnd, cell.rowStart, cell.rowEnd])]).toEqual([0, [[14, 15, 2, 3]]]);
    run.halfShift = 0.5;
    expect(starCells(preview, page, doc).map((cell) => [cell.colStart, cell.colEnd, cell.rowStart, cell.rowEnd])).toEqual([[14, 16, 2, 3]]);
  });

  it("几个 * 各补各的：提示给的次序是乱的也按落点排，每个 * 记下自己补到了哪一格", () => {
    // 右小列 5 格：乙 * 乙 乙 *；左小列：又 乙 乙 乙
    const late = { insertAt: edited.indexOf("又"), certain: true, rangeEnd: edited.indexOf("又"), count: 1, scan: { band: 0, col: 1, row: 9 }, cell: { band: 0, col: 1, row: 6 } };
    const early = { ...late, insertAt: edited.indexOf("乙", edited.indexOf("乙") + 1), rangeEnd: edited.indexOf("乙", edited.indexOf("乙") + 1), scan: { band: 0, col: 1, row: 6 } };
    const preview = starPreview(edited, [late, early])!;
    expect(preview.text).toBe("@1\n\n#甲\n乙*乙乙*又乙乙乙\n");
    expect(preview.spots.map((spot) => [spot.from, spot.at])).toEqual([[edited.indexOf("又"), edited.indexOf("又") + 1], [edited.indexOf("乙", 8), edited.indexOf("乙", 8)]]);
    const doc = parseKangxiDocument(preview.text), page = layout3(doc)[0];
    expect(starCells(preview, page, doc).map((cell) => [cell.key, cell.star, cell.colStart, cell.rowStart, cell.rowEnd]))
      .toEqual([["0:1:9", 1, 15, 6, 7], ["0:1:6", 1, 15, 3, 4]]);
  });

  it("两条大列：格跟着大列走（正文靠右，第 2 大列的右小列是版框第 14 列）", () => {
    const text = "@1\n\n#甲\n乙乙$\n#丁\n丙丙又丙丙\n";
    const [hint] = starsFor(text, text.replace("又", "*又"));
    expect(hint.cell).toEqual({ band: 1, col: 1, row: 4 });
    expect(withStars(text, [hint]).cells).toEqual([{ key: "1:1:4", title: hintTitle(hint), uncertain: false, star: 1, colStart: 13, colEnd: 14, rowStart: 4, rowEnd: 5 }]);
  });
});

describe("两层预览套起来：先补圈注、再补 *", () => {
  // 第 1 大列的正文缺一个 *；第 2 大列顶上的字头 丁 缺圈注 二
  const reference = "@1\n\n#甲\n乙乙*又乙乙$\n#(二)#丁\n戊戊\n";
  const draft = "@1\n\n#甲\n乙乙又乙乙$\n#丁\n戊戊\n";
  const you = draft.indexOf("又"), ding = draft.indexOf("丁");
  const laidTwo = () => {
    const ref = parseKangxiDocument(reference);
    const scan: ScanGrid = { ...gridFor(laid(reference)), rings: ringsFor(ref, laid(reference)) };
    const doc = parseKangxiDocument(draft);
    const rings = ringPreview(draft, resolveRings(doc, laid(draft), scan, draft))!;
    // 缺 * 的对齐在补了圈注的那层文本上做
    const stars = starPreview(rings.text, starsFor(rings.text, reference))!;
    const shown = parseKangxiDocument(stars.text);
    const page = layout3(shown)[0];
    const lifted = liftRings(rings, stars);
    return { rings, stars, shown, page, lifted, map: through(rings, stars), ringsShown: ringShown(lifted, page, shown) };
  };

  it("最外层的文本就是两样都补上之后；换算以它为准", () => {
    const { stars, map } = laidTwo();
    expect(stars.text).toBe(reference);
    // * 插在「又」之前：停在「又」上的光标算在 * 之前；丁 前面多了一个圈注和一个 *
    expect([map.at(you), map.at(ding), stars.text.indexOf("又"), stars.text.indexOf("丁")]).toEqual([you, ding + 5, you + 1, ding + 5]);
    expect([map.back(stars.text.indexOf("丁")), map.back(stars.text.indexOf("又") + 1), map.back(stars.text.indexOf("#丁"))]).toEqual([ding, you + 1, ding - 1]);
    // 对齐在补了圈注的那层上做：圈注排在 * 后面，落点与真实文本里的一样
    expect(stars.hints[0].insertAt).toBe(you);
  });

  it("环与 * 的格都在最外层的版式上：环在第 2 大列顶上（版框第 13、14 列），* 在第 1 大列右小列第 5 行（第 16 列）", () => {
    const { stars, shown, page, lifted, ringsShown, rings } = laidTwo();
    expect(ringsShown.cells.map((cell) => [cell.label, cell.colStart, cell.colEnd, cell.rowStart, cell.rowEnd])).toEqual([["二", 12, 14, 0, 2]]);
    expect(ringsShown.circles.size).toBe(1);
    expect(starCells(stars, page, shown).map((cell) => [cell.star, cell.colStart, cell.colEnd, cell.rowStart, cell.rowEnd])).toEqual([[1, 15, 16, 4, 5]]);
    // * 排在圈注前面：环在假文本里的位置往后挪了一个 *
    expect([rings.ghosts[0].at, lifted.ghosts[0].at, lifted.text.indexOf("二")]).toEqual([ding - 1, ding, ding + 2]);
    expect([rings.text.indexOf("二"), lifted.text.indexOf("二")]).toEqual([ding + 1, ding + 2]);
    expect([lifted.at(ding), lifted.back(lifted.at(ding))]).toEqual([ding + 5, ding]);
  });

  it("只有一层时 through 原样返回它，两层都没有时换算是恒等的", () => {
    const { rings, stars } = laidTwo();
    expect(through(rings, null)).toBe(rings);
    expect(through(null, stars)).toBe(stars);
    const none = through(null, null);
    expect([none.at(7), none.back(7)]).toEqual([7, 7]);
    expect(liftRings(rings, null)).toBe(rings);
  });
});

describe("圈注预览：编辑器里的标记", () => {
  it("未录的圈：在插入位置显示补上去的源码 #(标签)，说明与原图侧相同；读得出标签的补上后光标就落在末尾", () => {
    expect(ringInlineHint(nine)).toEqual({
      id: ringKey(nine.ring), pos: nine.insertAt, title: ringTitle(nine), insert: "#(九)", uncertain: false, ring: true,
    });
    expect(draft.slice(nine.insertAt, nine.insertAt + 2)).toBe("#甲");
    // 同一叠的下圈：插在 九 之后、字头之前
    expect(ringInlineHint(zeng)).toMatchObject({ pos: nine.insertAt, insert: "#(增)" });
  });

  it("标签读不出、与余画对不上、余画还没查到的：补的是空的 #()，光标放进括号里", () => {
    const [unread] = pendingOf(draft, reference, { 0: null });
    expect(unread.ring.label).toBeNull();
    expect(ringInlineHint(unread)).toMatchObject({ insert: "#()", caret: 2 });
    const clash = { ...nine, insert: "#()", ring: { ...nine.ring, label: null, conflict: { label: "九", extra: 8 } } };
    expect(ringInlineHint(clash)).toMatchObject({ insert: "#()", caret: 2 });
    // 余画没查到：标签还在环上，补上去的却是空的 #()
    expect(ringInlineHint({ ...nine, withheld: true, insert: "#()" })).toMatchObject({ insert: "#()", caret: 2 });
  });

  it("页尾的圈：接在页尾另起一行；落点拿不准的标成不确定", () => {
    const tail = `@1\n\n#甲\n${"乙".repeat(18)}\n${"乙".repeat(18)}\n#(十九)\n`;
    const [hint] = pendingOf(tail.replace("#(十九)\n", ""), tail);
    expect(hint.insert).toBe("#(十九)\n");
    expect(ringInlineHint(hint)).toMatchObject({ pos: hint.insertAt, insert: "#(十九)\n" });
    expect(ringInlineHint(hint)?.caret).toBeUndefined();
    expect(ringInlineHint({ ...nine, certain: false })?.uncertain).toBe(true);
  });

  it("已录的、已补了空 #() 的、找不到落点的没有", () => {
    expect(ringInlineHint({ ...nine, done: true })).toBeNull();
    expect(ringInlineHint({ ...nine, open: true })).toBeNull();
    expect(ringInlineHint({ ...nine, insertAt: null })).toBeNull();
  });
});
