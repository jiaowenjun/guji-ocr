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
