// @vitest-environment jsdom
// 真实 DatasetView → IR → 原图圈注对齐 → 原图侧的圈与编辑器的插入命令；只替换编辑器输入和无布局能力的外壳。
import { act, createElement, useImperativeHandle, type ComponentProps, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DatasetView } from "../src/components/dataset/DatasetView";
import type { GujiEditor } from "../src/components/editor/GujiEditor";
import type { ScanGrid } from "../src/components/dataset/scan-grid";
import { KANGXI_DATASET, parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";
import { bandCursorTarget } from "../src/ir/linkage";
import { gridFor, ringsFor } from "./helpers/scan-grid-fixture";

let editor: ComponentProps<typeof GujiEditor>;
const revealPosition = vi.fn();
const insertText = vi.fn();
vi.mock("../src/components/editor/GujiEditor", () => ({
  GujiEditor: (props: ComponentProps<typeof GujiEditor>) => {
    editor = props;
    useImperativeHandle(props.ref, () => ({ revealPosition, insertText }), []);
    return null;
  },
}));
vi.mock("../src/components/dataset/HeadwordStrip", () => ({ HeadwordStrip: () => null }));
vi.mock("../src/components/ui/resizable", () => {
  const panel = ({ children }: { children: ReactNode }) => createElement("div", null, children);
  return { ResizablePanelGroup: panel, ResizablePanel: panel, ResizableHandle: () => null };
});

interface Book { image: string; source: string; grid: ScanGrid }
const books = new Map<number, Book>();
/** crawl-strokes 的应答：码位 → 余画；没列出的字是 null（站方未收）。strokeOutages = 查询先失败几次 */
let strokeTable: Record<number, number | null> = {};
let strokeOutages = 0;
let strokeCalls = 0;
/** 应答里不带余画字段（接口出错时的样子） */
let strokeMalformed = false;
const strokesOf = (table: Record<string, number | null>) => Object.fromEntries(Object.entries(table).map(([head, extra]) => [head.codePointAt(0)!, extra]));
let root: Root | null = null;
let container: HTMLDivElement;

const rings = () => [...container.querySelectorAll<HTMLElement>("[data-scan-ring]")];
/** 渲染图上的圈注预览（盖在圈注将占的大字格上的环） */
const matrixRings = () => [...container.querySelectorAll<HTMLButtonElement>("[data-cell-hint-ring]")];
const button = (label: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === label)!;
const pageButton = (label: string) => document.querySelector<HTMLButtonElement>(`[aria-label="${label}"]`)!;
let opened = 0;
/** 等原图字格识别的防抖请求（切页后同样要等） */
const settle = () => act(async () => { await vi.advanceTimersByTimeAsync(250); });
/** 等余画查询的应答落地 */
const flush = () => act(async () => { await vi.advanceTimersByTimeAsync(0); });
/** 打开若干页：source 是数据集里的 .gj；原图的圈照 reference（缺省即 source）里的圈注给出，readLabels 可改写读出的标签 */
async function openPages(list: Array<{ source: string; reference?: string; labels?: Record<number, string | null>; tweak?: (grid: ScanGrid) => ScanGrid }>) {
  // 每页换一个图片名：识别结果按图片名缓存在模块里，同一页会沿用上一条用例的结果。
  books.clear();
  for (const [k, { source, reference = source, labels = {}, tweak = (g) => g }] of list.entries()) {
    const doc = parseKangxiDocument(reference);
    books.set(k + 1, { image: `r${++opened}.jpg`, source,
      grid: tweak({ ...gridFor(layout3(doc)[0]), rings: ringsFor(doc, layout3(doc)[0], labels) }) });
  }
  const toolbar = document.createElement("div");
  toolbar.id = "app-toolbar-slot";
  container = document.createElement("div");
  document.body.append(toolbar, container);
  root = createRoot(container);
  await act(async () => root!.render(createElement(DatasetView)));
  await settle(); // 挂载时那次防抖请求
}
const openPage = (source: string, reference = source, labels: Record<number, string | null> = {}, tweak?: (grid: ScanGrid) => ScanGrid) =>
  openPages([{ source, reference, labels, tweak }]);
const rightClick = (el: HTMLElement) => el.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2 }));
/** 去掉圈注，字头留一个 # */
const uncircled = (source: string) => source.replace(/#\([^#()\s]+\)/g, "#");
/** 当前文本自己排出来的页面（没有补圈注） */
const laidOf = (source: string) => layout3(parseKangxiDocument(source))[0];
const typed = (source: string, hint: { insertAt: number | null; insert: string }) =>
  hint.insertAt === null ? source : source.slice(0, hint.insertAt) + hint.insert + source.slice(hint.insertAt!);

beforeEach(() => {
  revealPosition.mockReset().mockImplementation((position: number) => editor.onCursor?.(position));
  insertText.mockReset();
  strokeTable = {}; strokeOutages = 0; strokeCalls = 0; strokeMalformed = false;
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/dataset/page-tool") {
      const body = JSON.parse(String(init?.body)) as { action?: string; codepoints?: number[] };
      if (body.action === "crawl-strokes") {
        strokeCalls += 1;
        if (strokeOutages > 0) { strokeOutages -= 1; throw new Error("database is locked"); }
        if (strokeMalformed) return { ok: true, json: async () => ({ ok: true }) };
        return { ok: true, json: async () => ({ ok: true, strokes: Object.fromEntries((body.codepoints ?? []).map((cp) => {
          const extra = strokeTable[cp] ?? null;
          return [String.fromCodePoint(cp), extra === null ? null : { radical: "", radical_strokes: 0, extra_strokes: extra, total_strokes: extra }];
        })) }) };
      }
      return { ok: true, json: async () => ({ ok: true, config: KANGXI_DATASET, pages: [...books].map(([page, { image }]) => ({ page, image, width: 1130, height: 1679 })) }) };
    }
    if (url === "/dataset/scan-grid") {
      const { grid } = books.get(JSON.parse(String(init?.body)).page as number)!;
      return { ok: true, json: async () => ({ ok: true, ...grid }) };
    }
    const gj = /\/(\d+)\.gj$/.exec(url);
    if (gj) return { ok: true, text: async () => books.get(Number(gj[1]))!.source };
    throw new Error(`Unexpected fetch: ${url}`);
  }));
  vi.useFakeTimers();
});

afterEach(async () => {
  if (root) await act(async () => root!.unmount());
  root = null;
  document.body.replaceChildren();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("原图圈注（数据集校对区）", () => {
  it("已录的圈是一圈不可点的描边；删去圈注后变成琥珀色带标签，点原图侧即在字头前补 #(增)，补上后回到描边", async () => {
    const reference = "@1\n\n#(增)甲\n乙乙乙乙\n";
    await openPage(reference);
    expect(rings().map((ring) => [ring.dataset.scanRing, ring.tagName])).toEqual([["done", "SPAN"]]);
    expect(rings()[0].title).toContain("已录入转写");

    const edited = uncircled(reference);
    await act(async () => editor.onChange(edited));
    const [ring] = rings();
    expect(ring!.dataset.scanRing).toBe("pending");
    expect(ring!.tagName).toBe("BUTTON");
    expect(ring!.textContent).toBe("增");
    expect(ring!.title).toContain("右起第1大列 · 第1行上方");
    expect(ring!.title).toContain("左键在字头前补 #(增)，右键删除提示");

    await act(async () => (ring as HTMLButtonElement).click());
    const [at, insert] = insertText.mock.calls[0];
    expect([edited.slice(at, at + 2), insert]).toEqual(["#甲", "#(增)"]);
    expect(editor.value).toBe(edited); // 组件不替用户改文本，只把命令交给编辑器
    expect(revealPosition).not.toHaveBeenCalled();

    await act(async () => editor.onChange(typed(edited, { insertAt: at, insert })));
    expect(rings().map((ring) => ring.dataset.scanRing)).toEqual(["done"]);
    expect(container.textContent).toContain("未保存");
  });

  it("草稿里一个圈都没有：每个圈带自己的标签，各指向自己的字头", async () => {
    const reference = "@1\n\n#(九)(增)甲\n乙乙乙乙$\n#(二)丁\n戊戊戊戊\n";
    const draft = "@1\n\n#甲\n乙乙乙乙\n#丁\n戊戊戊戊\n";
    await openPage(draft, reference);
    expect(rings().map((ring) => [ring.textContent, ring.dataset.scanRing])).toEqual([["九", "pending"], ["增", "pending"], ["二", "pending"]]);
    for (const ring of rings()) {
      insertText.mockClear();
      await act(async () => (ring as HTMLButtonElement).click());
      const [at, insert] = insertText.mock.calls[0];
      expect(draft.slice(at, at + 2)).toBe(insert === "#(二)" ? "#丁" : "#甲");
    }
    // 先补上圈的 九，再点下圈的 增：增 落在 九 之后、字头之前
    await act(async () => editor.onChange(draft.replace("#甲", "#(九)#甲")));
    insertText.mockClear();
    await act(async () => rings()[1].click());
    const [at, insert] = insertText.mock.calls[0];
    expect([insert, draft.replace("#甲", "#(九)#甲").slice(at - 4, at + 2)]).toEqual(["#(增)", "#(九)#甲"]);
  });

  it("标签读不出：补 #() 并把光标放进括号里", async () => {
    const reference = "@1\n\n#(增)甲\n乙乙乙乙\n";
    const edited = uncircled(reference);
    await openPage(edited, reference, { 0: null });
    expect(rings()[0].textContent).toBe("?");
    await act(async () => (rings()[0] as HTMLButtonElement).click());
    expect(insertText.mock.calls).toEqual([[edited.indexOf("#甲"), "#()"]]);
    expect(revealPosition).toHaveBeenLastCalledWith(edited.indexOf("#甲") + 2);

    // 没填标签就再点：不重复补，光标回到括号里；填上才算已录
    const typed = edited.replace("#甲", "#()#甲");
    await act(async () => editor.onChange(typed));
    insertText.mockClear();
    await act(async () => (rings()[0] as HTMLButtonElement).click());
    expect(insertText).not.toHaveBeenCalled();
    expect(revealPosition).toHaveBeenLastCalledWith(edited.indexOf("#甲") + 2);
    await act(async () => editor.onChange(typed.replace("#()", "#(增)")));
    expect(rings().map((ring) => ring.dataset.scanRing)).toEqual(["done"]);
  });

  it("原图圈与已录圈注的标签不同仍算已录；转写里找不到对应字头的圈只提示、点了不插", async () => {
    const reference = "@1\n\n#(增)甲\n乙乙乙乙\n";
    await openPage(reference, reference, { 0: "古" });
    expect(rings().map((ring) => ring.dataset.scanRing)).toEqual(["done"]);
    await openPage("@1\n\n", reference);
    expect(rings()[0].title).toContain("找不到对应的字头");
    await act(async () => (rings()[0] as HTMLButtonElement).click());
    expect(insertText).not.toHaveBeenCalled();
  });

  it("页尾的圈：点了接在页尾，叠放的下一个跟着接上", async () => {
    const reference = `@1\n\n#甲\n${"乙".repeat(18)}\n${"乙".repeat(18)}\n#(十九)\n#(增)\n`;
    const draft = reference.replace("#(十九)\n", "").replace("#(增)\n", "");
    await openPage(draft, reference);
    expect(rings().map((ring) => [ring.textContent, ring.title.includes("字头在下一页")])).toEqual([["十九", true], ["增", true]]);
    await act(async () => (rings()[0] as HTMLButtonElement).click());
    expect(insertText.mock.calls).toEqual([[draft.length, "#(十九)\n"]]);
    await act(async () => editor.onChange(draft + "#(十九)\n"));
    expect(rings().map((ring) => ring.dataset.scanRing)).toEqual(["done", "pending"]);
    await act(async () => (rings()[1] as HTMLButtonElement).click());
    expect(insertText.mock.calls).toEqual([[draft.length, "#(十九)\n"], [draft.length + "#(十九)\n".length, "#(增)\n"]]);
    await act(async () => editor.onChange(reference));
    expect(rings().map((ring) => ring.dataset.scanRing)).toEqual(["done", "done"]);
  });

  it("落点在两个字头之间拿不准：按余画选定字头，补在它前面", async () => {
    // 原图一个字头槽都没认出来：九 圈在 甲（8 画）、丙（9 画）之间拿不准
    const reference = "@1\n\n#(九)甲\n乙乙\n#丙\n乙乙\n";
    const draft = uncircled(reference);
    strokeTable = strokesOf({ 甲: 8, 丙: 9 });
    await openPage(draft, reference, {}, (g) => ({ ...g, large_rows: g.large_rows.map(() => []) }));
    await flush();
    expect(rings()[0].textContent).toBe("九");
    expect(rings()[0].dataset.scanRing).toBe("pending");
    expect(rings()[0].title).toContain("按字头「丙」的余画选定");
    await act(async () => (rings()[0] as HTMLButtonElement).click());
    expect(insertText.mock.calls).toEqual([[draft.indexOf("#丙"), "#(九)"]]);
  });

  it("读出的数字与所标字头的余画对不上：圈显示 ?，点击只补空的 #()", async () => {
    const reference = "@1\n\n#(九)甲\n乙乙乙乙\n";
    const draft = uncircled(reference);
    strokeTable = strokesOf({ 甲: 8 });
    await openPage(draft, reference);
    await flush();
    expect(rings()[0].textContent).toBe("?");
    expect(rings()[0].title).toContain("模板读作「九」，其下字头「甲」的余画是 8，两者不一致");
    await act(async () => (rings()[0] as HTMLButtonElement).click());
    expect(insertText.mock.calls).toEqual([[draft.indexOf("#甲"), "#()"]]);
    expect(revealPosition).toHaveBeenLastCalledWith(draft.indexOf("#甲") + 2);
  });

  it("余画查询失败：落点拿不准的数字圈先显示 ?，自动重试成功后给出数字", async () => {
    // 字头槽漏认：圈落在 甲 之后还是别处拿不准
    const reference = "@1\n\n#(九)甲\n乙乙乙乙\n";
    const draft = uncircled(reference);
    strokeTable = strokesOf({ 甲: 9 });
    strokeOutages = 1;
    await openPage(draft, reference, {}, (g) => ({ ...g, large_rows: g.large_rows.map(() => []) }));
    await flush();
    expect(rings()[0].textContent).toBe("?");
    expect(rings()[0].title).toContain("字头的余画还没查到，先不给数字");
    await act(async () => (rings()[0] as HTMLButtonElement).click());
    expect(insertText.mock.calls).toEqual([[draft.indexOf("#甲"), "#()"]]);
    expect(revealPosition).toHaveBeenLastCalledWith(draft.indexOf("#甲") + 2);
    // 一秒后重试，这次查到了：候选只有 甲，余画也合得上，落点定了
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    await flush();
    expect(rings()[0].textContent).toBe("九");
    expect(rings()[0].dataset.scanRing).toBe("pending");
    expect(rings()[0].title).toContain("按字头「甲」的余画选定");
  });

  it("重试三次仍失败就不再试；要查的字头换了，重新计数", async () => {
    const reference = "@1\n\n#(九)甲\n乙乙乙乙\n";
    const draft = uncircled(reference);
    strokeTable = strokesOf({ 甲: 9 });
    strokeOutages = 99;
    await openPage(draft, reference, {}, (g) => ({ ...g, large_rows: g.large_rows.map(() => []) }));
    await flush();
    let before = strokeCalls;
    for (const wait of [1000, 3000, 9000, 60000]) await act(async () => { await vi.advanceTimersByTimeAsync(wait); });
    await flush();
    expect(strokeCalls - before).toBe(3);                    // 一秒、三秒、九秒各试一次，之后不再试
    expect(rings()[0].textContent).toBe("?");
    // 转写里多出一个字头：圈可能标的字头多了一个，要查的清单变了，重新试三次
    await act(async () => editor.onChange(draft + "#丁\n"));
    await flush();
    before = strokeCalls;
    for (const wait of [1000, 3000, 9000, 60000]) await act(async () => { await vi.advanceTimersByTimeAsync(wait); });
    await flush();
    expect(strokeCalls - before).toBe(3);
    expect(rings()[0].textContent).toBe("?");
  });

  it("余画应答里没有数据：按没查到处理，落点拿不准的数字圈显示 ?", async () => {
    const reference = "@1\n\n#(九)甲\n乙乙乙乙\n";
    const draft = uncircled(reference);
    strokeMalformed = true;
    await openPage(draft, reference, {}, (g) => ({ ...g, large_rows: g.large_rows.map(() => []) }));
    await flush();
    expect(rings()[0].textContent).toBe("?");
    expect(rings()[0].title).toContain("字头的余画还没查到，先不给数字");
  });

  it("字格开关不影响圈注提示：格线开或关，圈照旧显示", async () => {
    const reference = "@1\n\n#(增)甲\n乙乙乙乙\n";
    await openPage(uncircled(reference), reference);
    expect(rings()).toHaveLength(1);
    await act(async () => button("字格关").click());
    expect(container.querySelector(".scan-cell-rule")).not.toBeNull();
    expect(rings()).toHaveLength(1);
    await act(async () => button("字格开").click());
    expect(rings()).toHaveLength(1);
  });

  it("转写里没有的圈在三处都有：原图的圈、渲染图上它将占的大字格（字头现在所在的格）、编辑器插入位置的 #(标签)", async () => {
    const reference = "@1\n\n#(增)甲\n乙乙乙乙\n";
    const edited = uncircled(reference);
    await openPage(edited, reference);
    const at = edited.indexOf("#甲");
    // 渲染图：最右大列的两小列是版框第 15、16 列，字头占第 1、2 行——圈补上后就在这一格，字头下移一格
    expect(matrixRings().map((mark) => [mark.textContent, mark.dataset.cellHint, mark.style.gridColumn, mark.style.gridRow])).toEqual([["增", "certain", "15 / 17", "1 / 3"]]);
    expect(matrixRings()[0].title).toBe(rings()[0].title);
    expect(container.querySelectorAll("[data-cell-hint]")).toHaveLength(1);
    // 编辑器：插入位置在字头的 # 之前，标记就是补上去的源码
    expect(editor.hints).toHaveLength(1);
    expect(editor.hints![0]).toMatchObject({ pos: at, insert: "#(增)", title: rings()[0].title, uncertain: false, ring: true });
    expect(editor.hints![0]!.id).toMatch(/^ring:/);
    expect(edited.slice(editor.hints![0]!.pos, editor.hints![0]!.pos + 2)).toBe("#甲");

    // 点渲染图上的环：与点原图的圈是同一条命令
    await act(async () => matrixRings()[0].click());
    expect(insertText.mock.calls).toEqual([[at, "#(增)"]]);
    expect(editor.value).toBe(edited);

    // 补上之后三处都没有了，原图上只剩已录的描边
    await act(async () => editor.onChange(typed(edited, { insertAt: at, insert: "#(增)" })));
    expect([rings().map((ring) => ring.dataset.scanRing), matrixRings(), editor.hints]).toEqual([["done"], [], []]);
  });

  it("三处同进同退：任一处右键删除，三处一起消失；已补了空 #() 的只剩原图的圈", async () => {
    const reference = "@1\n\n#(增)甲\n乙乙乙乙\n";
    const three = () => [rings(), matrixRings(), editor.hints].map((marks) => marks.length);
    await openPage(uncircled(reference), reference);
    expect(three()).toEqual([1, 1, 1]);
    await act(async () => rightClick(matrixRings()[0]));
    expect(three()).toEqual([0, 0, 0]);
    expect(insertText).not.toHaveBeenCalled();
    expect(editor.value).toBe(uncircled(reference));

    // 编辑器侧右键
    await openPage(uncircled(reference), reference);
    await act(async () => editor.onDismissHint!(editor.hints![0]!));
    expect(three()).toEqual([0, 0, 0]);

    // 标签读不出：环里是 ?，编辑器预览是 #()、补上后光标进括号；空 #() 已经补在那里时，文字里已经有了，
    // 渲染图和编辑器不再预览，原图的圈留着等填
    await openPage(uncircled(reference), reference, { 0: null });
    expect(three()).toEqual([1, 1, 1]);
    expect([matrixRings()[0].textContent, editor.hints![0]!.insert, editor.hints![0]!.caret]).toEqual(["?", "#()", 2]);
    await act(async () => editor.onChange(uncircled(reference).replace("#甲", "#()#甲")));
    expect(three()).toEqual([1, 0, 0]);
  });

  it("叠放的圈都没录：渲染图上两格上下相连（上面的先补，字头往下移一格）；编辑器同一位置只画一个标记，补了上面的才出现下面的", async () => {
    const reference = "@1\n\n#(九)(增)甲\n乙乙乙乙\n";
    const draft = uncircled(reference).replace("(增)", ""); // 两个圈都去掉
    await openPage(draft, reference);
    expect(matrixRings().map((mark) => [mark.textContent, mark.style.gridRow])).toEqual([["九", "1 / 3"], ["增", "3 / 5"]]);
    // 两个圈的插入位置相同：编辑器里只画得出一个标记，是排在前面的 九
    expect(editor.hints!.map((hint) => [hint.insert, hint.pos])).toEqual([["#(九)", draft.indexOf("#甲")], ["#(增)", draft.indexOf("#甲")]]);
    await act(async () => editor.onChange(draft.replace("#甲", "#(九)#甲")));
    expect(matrixRings().map((mark) => [mark.textContent, mark.style.gridRow])).toEqual([["增", "3 / 5"]]);
    expect(editor.hints!.map((hint) => [hint.insert, hint.pos])).toEqual([["#(增)", draft.indexOf("#甲") + "#(九)".length]]);
    // 下圈已录：九 的格是已录圈注现在的格（字头在它下面一格）
    const lower = uncircled(reference);
    await openPage(lower, reference);
    expect(rings().map((ring) => [ring.textContent, ring.dataset.scanRing])).toEqual([["九", "pending"], ["", "done"]]);
    expect(matrixRings().map((mark) => [mark.textContent, mark.style.gridRow])).toEqual([["九", "1 / 3"]]);
    expect(editor.hints!.map((hint) => [hint.insert, hint.pos])).toEqual([["#(九)", lower.indexOf("#(增)")]]);
  });

  it("页尾的圈：渲染图上画在末列正文之后，编辑器在文末；点了接在页尾", async () => {
    const reference = `@1\n\n#甲\n${"乙".repeat(18)}\n${"乙".repeat(18)}\n#(十九)\n`;
    const draft = reference.replace("#(十九)\n", "");
    await openPage(draft, reference);
    // 字头 2 行、36 个字两小列各 18 行：正文到第 20 行
    expect(matrixRings().map((mark) => [mark.textContent, mark.style.gridColumn, mark.style.gridRow])).toEqual([["十九", "15 / 17", "21 / 23"]]);
    expect(editor.hints![0]).toMatchObject({ pos: draft.length, insert: "#(十九)\n" });
    await act(async () => matrixRings()[0].click());
    expect(insertText.mock.calls).toEqual([[draft.length, "#(十九)\n"]]);
  });

  it("渲染图按「圈注补上之后」排版：环独占一格，字头排在它下面，那一格里的带圈大字只占位；光标联动照常指向同一个字头", async () => {
    const reference = "@1\n\n#(增)甲\n乙乙乙乙\n";
    const edited = uncircled(reference);
    await openPage(edited, reference);
    const slot = container.querySelector<HTMLElement>(".m-circle-ghost")!;
    expect([slot.style.gridColumn, slot.style.gridRow, slot.children.length]).toEqual(["1 / span 2", "1 / span 2", 0]);
    expect(container.querySelectorAll(".m-ring")).toHaveLength(0);
    const head = [...container.querySelectorAll<HTMLElement>(".m-large")].find((el) => el.textContent === "甲")!;
    expect(head.style.gridRow).toBe("3 / span 2");
    // 真实文本里字头还在第 1、2 行：编辑器的光标偏移是真实文本的，渲染图照样点亮它
    expect(laidOf(edited).bands[0].items.find((item) => item.kind === "large")!.r).toBe(0);
    await act(async () => editor.onCursor?.(edited.indexOf("甲") + 1));
    expect(container.querySelector(".m-large.m-char-active")?.textContent).toBe("甲");
    expect(container.querySelector(".m-band-active .m-large")?.textContent).toBe("甲");
  });

  it("圈注把末尾的字挤到下一条大列时：那一格排在下一条大列，光标停在它后面时点亮的也是那一格", async () => {
    const reference = `@1\n\n#(增)甲\n${"乙".repeat(44)}\n`;
    const edited = uncircled(reference);
    await openPage(edited, reference);
    // 当前文本：字头 2 行 + 44 个字两小列各 22 行，正好排满一条大列；补上圈注后最后两个字被挤到第 2 大列
    expect(laidOf(edited).bands).toHaveLength(1);
    const bands = container.querySelectorAll<HTMLElement>(".m-band");
    expect(bands).toHaveLength(2);
    const last = [...container.querySelectorAll<HTMLElement>(".m-cell")].at(-1)!;
    expect(last.closest(".m-band")).toBe(bands[1]);
    expect(matrixRings()[0].style.gridRow).toBe("1 / 3");
    // 光标在最后一个「乙」之后（真实文本的偏移）：亮的是第 2 大列和那一格
    await act(async () => editor.onCursor?.(edited.length - 1));
    expect([...bands].map((band) => band.classList.contains("m-band-active"))).toEqual([false, true]);
    expect(last.classList.contains("m-char-active")).toBe(true);
    // 落在圈注插入点上（字头的 # 之前）：算在圈注之前，字头不亮
    await act(async () => editor.onCursor?.(edited.indexOf("#甲")));
    expect(container.querySelector(".m-char-active")).toBeNull();
  });

  it("从渲染图定位回编辑器：双击字格、点大列空白处，落点都换算回真实文本的偏移", async () => {
    const reference = "@1\n\n#(增)甲\n乙乙乙乙$\n#丁\n戊戊戊戊\n";
    const edited = uncircled(reference);
    await openPage(edited, reference);
    // 第 1 大列的圈注占了 4 个字符：假文本里第 2 大列开头的偏移比真实文本多 4
    const real = parseKangxiDocument(edited);
    // 双击第 1 大列圈注后面的「乙」（真实文本第 3 行，渲染图第 5 行）
    const cells = [...container.querySelectorAll<HTMLElement>(".m-cell")];
    const first = cells[0]!;
    expect([first.textContent, first.closest(".m-run")!.style.gridRow]).toEqual(["乙", "5 / span 2"]);
    await act(async () => first.dispatchEvent(new MouseEvent("dblclick", { bubbles: true, cancelable: true, detail: 2 })));
    expect(revealPosition.mock.calls).toEqual([[edited.indexOf("乙") + 1]]);
    // 第 2 大列的「丁」
    revealPosition.mockClear();
    const ding = [...container.querySelectorAll<HTMLElement>(".m-large")].find((el) => el.textContent === "丁")!;
    await act(async () => ding.dispatchEvent(new MouseEvent("dblclick", { bubbles: true, cancelable: true, detail: 2 })));
    expect(revealPosition.mock.calls).toEqual([[edited.indexOf("丁") + 1]]);
    // 点第 2 大列的空白处：定位到那一大列的开头，与按真实文本算出来的一样
    revealPosition.mockClear();
    await act(async () => container.querySelectorAll<HTMLElement>(".m-band")[1]!.click());
    // （按假文本算会多出 4）
    expect(bandCursorTarget(real, edited, 1, 1)).toBe(edited.indexOf("丁") + 1);
    expect(revealPosition.mock.calls).toEqual([[edited.indexOf("丁") + 1]]);
  });

  it("缺 * 的提示排在圈注之后：格落在假文本的版式上（整体下移一格），补的位置换算回真实文本", async () => {
    const reference = "@1\n\n#(增)甲\n乙乙乙*又乙乙乙\n";
    const edited = uncircled(reference).replace("*", "");
    await openPage(edited, reference);
    const star = container.querySelector<HTMLElement>("[data-cell-hint]:not([data-cell-hint-ring])")!;
    // 圈注占第 1、2 行，字头第 3、4 行，「又」在第 7 行（真实文本的版式里是第 5 行）
    expect([star.style.gridColumn, star.style.gridRow]).toEqual(["16 / 17", "8 / 9"]);
    expect(container.querySelector<HTMLElement>(".m-circle-ghost")!.style.gridRow).toBe("1 / span 2");
    const hints = editor.hints!;
    expect(hints).toHaveLength(2);
    const missing = hints.find((hint) => !hint.ring)!;
    expect([edited.slice(missing.pos, missing.pos + 1), missing.insert]).toEqual(["又", "*"]);
    await act(async () => star.click());
    expect(insertText.mock.calls).toEqual([[edited.indexOf("又"), "*"]]);
  });

  it("右键删除提示：圈消失、不动文本，继续编辑不再出现；换页不影响别的页，回来后恢复显示", async () => {
    const reference = "@1\n\n#(增)甲\n乙乙乙乙\n", next = "@2\n\n#(二)丁\n戊戊戊戊\n";
    await openPages([{ source: uncircled(reference), reference }, { source: uncircled(next), reference: next }]);
    expect(rings()).toHaveLength(1);
    await act(async () => rightClick(rings()[0]));
    expect(rings()).toEqual([]);
    expect(insertText).not.toHaveBeenCalled();
    expect(container.textContent).toContain(".gj 编辑器 · @1 · 与数据集一致"); // 没有改动文本

    // 继续编辑：同一个圈不再报
    await act(async () => editor.onChange(uncircled(reference).replace("甲", "丁")));
    expect(rings()).toEqual([]);

    // 第二页的圈照常显示，右键同样只记在那一页
    await act(async () => pageButton("下一页").click());
    await settle();
    expect(container.textContent).toContain(".gj 编辑器 · @2");
    expect(rings().map((ring) => ring.textContent)).toEqual(["二"]);
    await act(async () => rightClick(rings()[0]));
    expect(rings()).toEqual([]);

    // 回到第一页：提示重新出现
    await act(async () => pageButton("上一页").click());
    await settle();
    expect(container.textContent).toContain(".gj 编辑器 · @1");
    expect(rings().map((ring) => ring.textContent)).toEqual(["增"]);
  });
});
