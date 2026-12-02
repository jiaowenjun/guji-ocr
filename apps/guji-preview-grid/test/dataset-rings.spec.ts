// @vitest-environment jsdom
// 真实 DatasetView → IR → 原图圈注对齐 → 原图侧的圈与编辑器的插入命令；只替换编辑器输入和无布局能力的外壳。
// 「格式化先确认圈注预览」那一段里 /dataset/save 模拟服务端写盘，保存请求留给服务端的历史规则核对。
import { act, createElement, useImperativeHandle, type ComponentProps, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { toast } from "sonner";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DatasetView } from "../src/components/dataset/DatasetView";
import type { GujiEditor } from "../src/components/editor/GujiEditor";
import type { ScanGrid } from "../src/components/dataset/scan-grid";
import type { SaveRequest } from "../src/components/dataset/autosave";
import { formatDocument } from "../src/components/dataset/format-document";
import { overflowNote, truncateOverflow } from "../src/components/dataset/format-overflow";
import { KANGXI_DATASET, parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";
import { bandCursorTarget } from "../src/ir/linkage";
import { planHistory, replayHistory, textHash } from "../scripts/dataset-save-plugin";
import { loadScanImages, gridFor, ringsFor } from "./helpers/scan-grid-fixture";

vi.mock("sonner", () => {
  const toast = Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), warning: vi.fn(), loading: vi.fn(), dismiss: vi.fn() });
  return { toast };
});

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
/** 发出的余画查询（请求体）：同一字头几处收录时余画随页而异，请求须带本页页号 */
const strokeRequests: Array<{ codepoints?: number[]; page?: number }> = [];
/** 应答里不带余画字段（接口出错时的样子） */
let strokeMalformed = false;
/** 发出的保存请求（按先后）；saveBehavior 是服务端对它的处置 */
const saves: SaveRequest[] = [];
let saveBehavior: "ok" | "fail" | "hang" = "ok";
/** 悬着不回的保存请求的放行函数 */
const held: Array<() => void> = [];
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
const settle = async () => { await act(async () => { await vi.advanceTimersByTimeAsync(250); }); await loadScanImages(container); };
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
  strokeTable = {}; strokeOutages = 0; strokeCalls = 0; strokeMalformed = false; strokeRequests.length = 0;
  saves.length = 0; saveBehavior = "ok"; held.length = 0;
  localStorage.clear();
  vi.clearAllMocks();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/dataset/page-tool") {
      const body = JSON.parse(String(init?.body)) as { action?: string; codepoints?: number[]; page?: number };
      if (body.action === "crawl-strokes") {
        strokeCalls += 1;
        strokeRequests.push(body);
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
    if (url === "/dataset/save") {
      // 写盘是同步记下的：卸载时那次送出不能落到下一条用例的书上
      const request = JSON.parse(String(init?.body)) as SaveRequest;
      saves.push(request);
      if (saveBehavior === "hang") await new Promise<void>((resolve) => held.push(resolve));
      if (saveBehavior === "fail") return { ok: false, json: async () => ({ ok: false, error: "磁盘已满" }) };
      books.get(request.page)!.source = request.content;
      return { ok: true, json: async () => ({ ok: true, changed: true, recorded: request.changes.length }) };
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

  it("余画查询带上本页页号：同一字头几处收录时余画随页而异，后端按页位取卡", async () => {
    // 𠂳 在书里两处收录（@350 丿部餘 7、@4396 糸部餘 4），爬取库的旧记录只存了第一处（4）：
    // 请求不带页号时 @350 的圈注会被拿去跟 4 核对而误报冲突。这里页号是夹具的第 1 页
    const reference = "@1\n\n#(七)𠂳\n乙乙乙乙\n";
    const draft = uncircled(reference);
    strokeTable = strokesOf({ "𠂳": 7 });
    await openPage(draft, reference);
    await flush();
    expect(strokeRequests.map(({ codepoints, page }) => ({ codepoints, page })))
      .toEqual([{ codepoints: ["𠂳".codePointAt(0)], page: 1 }]);
    expect(rings()[0].textContent).toBe("七");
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

  it("缺 * 的提示排在圈注之后：渲染图先补圈注、再补 *，* 自己占一格、盖着自己的标记，补的位置换算回真实文本；补上后版面不跳", async () => {
    const reference = "@1\n\n#(增)甲\n乙乙乙*又乙乙乙\n";
    const edited = uncircled(reference).replace("*", "");
    await openPage(edited, reference);
    const star = container.querySelector<HTMLElement>("[data-cell-hint-star]")!;
    // 右小列 乙乙乙 之后是 * 自己的格（版框第 16 列第 8 行），「又」在左小列顶上——就是原图那份的版式
    expect([star.textContent, star.className, star.style.gridColumn, star.style.gridRow]).toEqual(["*", "m-cell-hint m-cell-hint-star", "16 / 17", "8 / 9"]);
    expect(container.querySelector<HTMLElement>(".m-circle-ghost")!.style.gridRow).toBe("1 / span 2");
    expect(container.querySelectorAll("[data-cell-hint]")).toHaveLength(2);   // 环和 *，各占自己的格
    const hints = editor.hints!;
    expect(hints).toHaveLength(2);
    const missing = hints.find((hint) => !hint.ring)!;
    expect([edited.slice(missing.pos, missing.pos + 1), missing.insert]).toEqual(["又", "*"]);
    await act(async () => star.click());
    expect(insertText.mock.calls).toEqual([[edited.indexOf("又"), "*"]]);
    // 只补上 *（圈注还留着预览）：版面一格不动，* 的标记换成真的空位
    const cells = () => [...container.querySelectorAll<HTMLElement>(".m-cell")].map((cell) => [cell.textContent, cell.closest(".m-run")!.style.gridRow]);
    const before = cells();
    // 光标停在真实文本最后一个「乙」之后（左小列末尾那格，排在预览的圈注和 * 后面）：点亮的正是那一格
    const shown = [...container.querySelectorAll<HTMLElement>(".m-cell")];
    expect(shown.map((cell) => cell.textContent)).toEqual(["乙", "乙", "乙", " ", "又", "乙", "乙", "乙"]);
    await act(async () => editor.onCursor?.(edited.length - 1));
    expect(shown.filter((cell) => cell.classList.contains("m-char-active"))).toEqual([shown.at(-1)]);
    // 双击那一格：定位回真实文本里这个字之后
    revealPosition.mockClear();
    await act(async () => shown.at(-1)!.dispatchEvent(new MouseEvent("dblclick", { bubbles: true, cancelable: true, detail: 2 })));
    expect(revealPosition.mock.calls).toEqual([[edited.length - 1]]);
    await act(async () => editor.onChange(edited.replace("又", "*又")));
    expect(cells()).toEqual(before);
    expect(container.querySelector("[data-cell-hint-star]")).toBeNull();
    expect(container.querySelector("[data-cell-hint-ring]")).not.toBeNull();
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

describe("点格式化：先把未录的圈注预览都确认掉，再格式化", () => {
  const format = (source: string) => formatDocument(source, KANGXI_DATASET.layout).text;
  // 右起第 1 大列：九、增 叠在字头 甲 上；第 2 大列：十二 在字头 丁 上。standard 是补全了圈注的标准写法
  const standard = format("@1\n\n#(九)(增)甲\n乙乙乙乙$\n#(十二)丁\n戊戊戊戊\n");
  /** 草稿：标准写法去掉三个圈注 */
  const draft = standard.replace("#(九)(增)甲", "#甲").replace("#(十二)丁", "#丁");
  /** 逐个左键确认之后的写法：每个圈注自带 #，字头前还有一个 # */
  const accepted = draft.replace("#甲", "#(九)#(增)#甲").replace("#丁", "#(十二)#丁");
  /** 等保存的应答落地 */
  const saved = () => act(async () => { await vi.advanceTimersByTimeAsync(0); });
  /** 发出的保存请求：全文、来源、逐处改动的事件名 */
  const sent = () => saves.map((save) => [save.content, save.reason, save.changes.map((change) => change.event)]);
  const confirmed = ["input.ring-confirm", "input.ring-confirm", "input.ring-confirm"];
  /** 三处的圈注预览：原图的圈、渲染图的环、编辑器的标记 */
  const previews = () => [rings().map((ring) => ring.dataset.scanRing), matrixRings().length, editor.hints?.length ?? 0];
  /** 发出的保存请求按服务端的规则各记下什么（首次保存还没有历史，先记基线），以及逐条重放出的全文 */
  const history = (before: string) => {
    const records = saves.flatMap((save, k) => planHistory({
      disk: k === 0 ? before : saves[k - 1]!.content, content: save.content, changes: save.changes, reason: save.reason,
      lastHash: k === 0 ? null : textHash(saves[k - 1]!.content), now: k + 1,
    }));
    return {
      kinds: records.map((record) => (record.k === "edit" ? `edit ${record.event}` : record.k === "text" ? `text ${record.reason}` : record.k)),
      texts: replayHistory(records.map((record) => JSON.stringify(record))).map((state) => state.text),
    };
  };

  it("三个圈注先按逐个左键的写法补上，写一次盘；格式化在补上之后的文本上做，再写一次。历史里先是一条条确认，再是整篇的 format", async () => {
    await openPage(draft, standard);
    expect(previews()).toEqual([["pending", "pending", "pending"], 3, 3]);
    expect(format(accepted)).toBe(standard); // 格式化把 #(九)#(增)#甲 归一成 #(九)(增)甲
    await act(async () => button("格式化").click());
    await saved();
    expect(sent()).toEqual([[accepted, undefined, confirmed], [standard, "format", []]]);
    // 位置是前面几处补上之后的：同一处先上圈、再下圈，然后是第 2 大列的
    const [head, ding] = [draft.indexOf("#甲"), draft.indexOf("#丁")];
    expect(saves[0]!.changes.map((change) => change.ops)).toEqual([
      [{ from: head, to: head, insert: "#(九)" }],
      [{ from: head + 4, to: head + 4, insert: "#(增)" }],
      [{ from: ding + 8, to: ding + 8, insert: "#(十二)" }],
    ]);
    expect(history(draft)).toEqual({
      kinds: ["baseline", ...confirmed.map((event) => `edit ${event}`), "text format"],
      texts: [
        draft,
        draft.replace("#甲", "#(九)#甲"),
        draft.replace("#甲", "#(九)#(增)#甲"),
        accepted,
        standard,
      ],
    });
    expect(editor.value).toBe(standard);
    expect(previews()).toEqual([["done", "done", "done"], 0, 0]);
    expect(container.textContent).toContain("与数据集一致");
    expect(toast.success).toHaveBeenLastCalledWith("@1 已格式化（先确认 3 处圈注；流式＋均式排版、括号归一、字头独占一行）并保存 0001.gj");
    // 不是点提示：编辑器没收到插入命令，逐个左键的 input.hint 也没有混进来
    expect(insertText).not.toHaveBeenCalled();
    expect(JSON.stringify(saves)).not.toContain("input.hint");
    // 再点一次：没有要补的圈注了，也已是标准写法
    saves.length = 0;
    await act(async () => button("格式化").click());
    await saved();
    expect(saves).toEqual([]);
    expect(toast.success).toHaveBeenLastCalledWith("@1 已是标准写法，无需格式化");
  });

  it("点「格式化并初校」：同样先确认预览，确认、格式化两次写盘之后才加页（改标签捎带在加页请求里）", async () => {
    await openPage(draft, standard);
    vi.mocked(fetch).mockClear(); // 挂载、识别字格、查余画的请求不算
    await act(async () => button("格式化并初校").click());
    await saved();
    expect(sent()).toEqual([[accepted, undefined, confirmed], [standard, "format", []]]);
    /** 这之后发出的请求按先后（重读清单的不算） */
    const pageTool = vi.mocked(fetch).mock.calls
      .filter(([url]) => url === "/dataset/page-tool")
      .map(([, init]) => JSON.parse(String(init?.body)) as { action?: string; setStatus?: unknown });
    const order = vi.mocked(fetch).mock.calls
      .map(([url, init]) => url === "/dataset/save" ? "save" : (JSON.parse(String(init?.body)) as { action?: string }).action)
      .filter((what) => what === "save" || what === "status" || what === "add");
    expect(order).toEqual(["save", "save", "add"]);
    expect(pageTool.find((body) => body.action === "add")?.setStatus).toEqual({ page: 1, to: "first" });
    expect(vi.mocked(toast.success).mock.calls.map(([message]) => message).slice(-2)).toEqual([
      "@1 已格式化（先确认 3 处圈注；流式＋均式排版、括号归一、字头独占一行）并保存 0001.gj",
      "已添加 @2",
    ]);
    expect(insertText).not.toHaveBeenCalled();
  });

  it("标签读不出的圈：补的是空的 #()，通知里说明有两处待填；格式化后原图上两个圈都留着等填，渲染图和编辑器里没有预览了", async () => {
    await openPage(draft, standard, { 0: null }); // 第 1 大列的两个圈都读不出：上圈留给读者，下圈按叠放次序推定为 增
    expect(matrixRings().map((mark) => mark.textContent)).toEqual(["?", "增", "十二"]);
    await act(async () => button("格式化").click());
    await saved();
    const withHoles = draft.replace("#甲", "#()#()#甲").replace("#丁", "#(十二)#丁");
    expect(sent()).toEqual([[withHoles, undefined, confirmed], [format(withHoles), "format", []]]);
    expect(saves[0]!.changes.map((change) => change.ops[0]!.insert)).toEqual(["#()", "#()", "#(十二)"]);
    // 空的 #() 是两个大字 ( )，格式化不动它，只把它后面的 # 并掉
    expect(editor.value).toContain("#()()甲");
    expect(rings().map((ring) => [ring.dataset.scanRing, ring.title.includes("已补上空的 #()")])).toEqual([["uncertain", true], ["uncertain", true], ["done", false]]);
    expect([matrixRings(), editor.hints]).toEqual([[], []]);
    expect(toast.success).toHaveBeenLastCalledWith(expect.stringContaining("先确认 3 处圈注（2 处补的是空的 #()，标签待填）"));
  });

  it("与逐个左键点完相同：读得出的、读不出的叠圈、页尾叠圈、落点拿不准的，点「格式化」补出来的文本都等于一个一个点出来的", async () => {
    /** 原图上还待补的圈：已补了空 #() 的圈也画成按钮（点了只把光标放回括号里），不算 */
    const waiting = () => rings().filter((ring) => ring.tagName === "BUTTON" && !ring.title.includes("已补上空的 #()"));
    /** 把原图上待补的圈从上到下逐个点完 */
    const clickAll = async (source: string) => {
      let current = source;
      for (let guard = 0; guard < 20; guard++) {
        const next = waiting()[0];
        if (!next) return current;
        insertText.mockClear();
        await act(async () => (next as HTMLButtonElement).click());
        const [at, insert] = insertText.mock.calls[0];
        current = current.slice(0, at) + insert + current.slice(at);
        await act(async () => editor.onChange(current));
      }
      throw new Error("点不完");
    };
    const tail = format(`@1\n\n#甲\n${"乙".repeat(18)}\n${"乙".repeat(18)}\n#(十九)\n#(增)\n`);
    const fuzzy = "@1\n\n#(九)甲\n乙乙\n#丙\n乙乙\n";
    const split = "@1\n\n#(增)甲\n乙乙乙乙$\n#(九)丁\n乙乙\n#丙\n乙乙\n";
    const cases: Array<{ source: string; reference: string; rings: number; labels?: Record<number, string | null>; tweak?: (grid: ScanGrid) => ScanGrid }> = [
      { source: draft, reference: standard, rings: 3 },
      { source: draft, reference: standard, rings: 3, labels: { 0: null } },
      { source: tail.replace("#(十九)\n", "").replace("#(增)\n", ""), reference: tail, rings: 2 },
      { source: uncircled(fuzzy), reference: fuzzy, rings: 1, tweak: (g) => ({ ...g, large_rows: g.large_rows.map(() => []) }) },
      // 第 2 大列的九 落点拿不准、字头余画又没查到：照旧给数字（余画查过了，只是站方没收录），重算时也得带着这份余画
      { source: uncircled(split), reference: split, rings: 2, tweak: (g) => ({ ...g, large_rows: g.large_rows.map((rows, band) => band === 1 ? [] : rows) }) },
    ];
    // 第 2 个用例是「上圈读不出、下圈按位次推定为增」：上圈补了空的 #() 之后，下圈补的也是空的 #()，不是 #(增)
    for (const [k, page] of cases.entries()) {
      // 每一轮都卸掉上一轮的页面：按钮是按文字在全文档里找的，留着旧页面会点到它的
      const fresh = async () => {
        if (root) await act(async () => root!.unmount()); // 卸载时的送出不落到下一轮
        await openPage(page.source, page.reference, page.labels, page.tweak);
        await flush();
      };
      await fresh();
      expect(waiting(), `用例 ${k}`).toHaveLength(page.rings);
      const clicked = await clickAll(page.source);
      expect(waiting(), `用例 ${k}`).toHaveLength(0);
      await fresh();
      await flush();
      saves.length = 0;
      await act(async () => button("格式化").click());
      await saved();
      expect(saves[0]!.reason, `用例 ${k}`).toBeUndefined();
      expect(saves[0]!.content, `用例 ${k}`).toBe(clicked);
      if (k === 1) expect([saves[0]!.content.includes("#()#()#甲"), saves[0]!.content.includes("#(增)")]).toEqual([true, false]);
      expect(waiting(), `用例 ${k}`).toHaveLength(0);
    }
  });

  it("右键删除的是排在最前面的那个预览：格式化从后面的补起，它不补", async () => {
    await openPage(draft, standard);
    await act(async () => rightClick(rings()[0])); // 九：不要这个提示
    await act(async () => button("格式化").click());
    await saved();
    const two = draft.replace("#甲", "#(增)#甲").replace("#丁", "#(十二)#丁");
    expect(sent()).toEqual([[two, undefined, confirmed.slice(0, 2)], [format(two), "format", []]]);
    expect(saves[0]!.changes.map((change) => change.ops[0]!.insert)).toEqual(["#(增)", "#(十二)"]);
    expect(editor.value).not.toContain("#(九)");
    expect(previews()).toEqual([["done", "done"], 0, 0]);
    expect(toast.success).toHaveBeenLastCalledWith(expect.stringContaining("先确认 2 处圈注；"));
  });

  it("之前点过、已经补了空 #() 的圈不再补：格式化只确认其余的预览", async () => {
    await openPage(draft, standard, { 0: null });
    // 先点最上面的圈：补了空的 #()，等填。同一叠的下面那个圈这时也只剩空的 #() 可补
    await act(async () => (rings()[0] as HTMLButtonElement).click());
    const [hole] = insertText.mock.calls[0];
    await act(async () => editor.onChange(draft.slice(0, hole) + "#()" + draft.slice(hole)));
    expect(rings()[0].title).toContain("已补上空的 #()");
    expect(previews()).toEqual([["uncertain", "pending", "pending"], 2, 2]);
    await act(async () => button("格式化").click());
    await saved();
    const [head, ding] = [draft.indexOf("#甲"), draft.indexOf("#丁")];
    expect(saves[0]!.changes.map((change) => change.ops)).toEqual([
      [{ from: head + "#()".length, to: head + "#()".length, insert: "#()" }],
      [{ from: ding + "#()#()".length, to: ding + "#()#()".length, insert: "#(十二)" }],
    ]);
    expect(saves[0]!.content).toBe(draft.replace("#甲", "#()#()#甲").replace("#丁", "#(十二)#丁"));
    expect(rings().filter((ring) => ring.title.includes("已补上空的 #()"))).toHaveLength(2);
    expect(editor.value).toContain("#()()甲");
    expect(toast.success).toHaveBeenLastCalledWith(expect.stringContaining("先确认 2 处圈注（1 处补的是空的 #()，标签待填）"));
  });

  it("落点拿不准的圈照补（与左键同样补在候选里最靠前的一处），通知里提醒核对", async () => {
    // 原图一个字头槽都没认出来、字头余画也查不到：九 圈在 甲、丙 之间拿不准
    const ref = "@1\n\n#(九)甲\n乙乙\n#丙\n乙乙\n";
    const source = uncircled(ref);
    await openPage(source, ref, {}, (g) => ({ ...g, large_rows: g.large_rows.map(() => []) }));
    await flush();
    expect(rings()[0].title).toContain("对应的字头不能确定");
    await act(async () => button("格式化").click());
    await saved();
    const at = source.indexOf("#甲");
    expect(saves[0]!.changes.map((change) => change.ops)).toEqual([[{ from: at, to: at, insert: "#(九)" }]]);
    expect(saves[0]!.changes[0]).toMatchObject({ event: "input.ring-confirm" });
    expect(editor.value).toBe(format(source.slice(0, at) + "#(九)" + source.slice(at)));
    expect(toast.success).toHaveBeenLastCalledWith("@1 已格式化（先确认 1 处圈注（1 处落点拿不准，请核对位置）；流式＋均式排版、括号归一、字头独占一行）并保存 0001.gj");
  });

  it("右键删除过的预览不算数：格式化不补它", async () => {
    await openPage(draft, standard);
    await act(async () => rightClick(rings()[1])); // 增：不要这个提示
    expect(previews()).toEqual([["pending", "pending"], 2, 2]);
    await act(async () => button("格式化").click());
    await saved();
    const two = draft.replace("#甲", "#(九)#甲").replace("#丁", "#(十二)#丁");
    expect(sent()).toEqual([[two, undefined, confirmed.slice(0, 2)], [format(two), "format", []]]);
    expect(saves[0]!.changes.map((change) => change.ops[0]!.insert)).toEqual(["#(九)", "#(十二)"]);
    expect(editor.value).not.toContain("#(增)");
    // 九、十二 已录；增 仍然没录，只是它的预览被删掉了
    expect(previews()).toEqual([["done", "done"], 0, 0]);
    expect(toast.success).toHaveBeenLastCalledWith(expect.stringContaining("先确认 2 处圈注；"));
  });

  it("圈注和缺 * 的预览都有：先补圈注、再在补了圈注的文本上补缺的 *，最后格式化；历史里两类各记各的", async () => {
    const both = format("@1\n\n#(增)甲\n乙乙乙*又乙乙乙\n");
    const source = both.replace("#(增)甲", "#甲").replace("*", "");
    expect([both.includes("#(增)甲"), both.includes("*")]).toEqual([true, true]);
    await openPage(source, both);
    // 原图侧：一个待补的圈（圈注）、一个缺 * 的标记；渲染图与编辑器各两处
    expect([rings().filter((ring) => ring.tagName === "BUTTON").length, container.querySelectorAll("[data-scan-hint]").length, matrixRings().length,
      container.querySelectorAll("[data-cell-hint-star]").length]).toEqual([1, 1, 1, 1]);
    await act(async () => button("格式化").click());
    await saved();
    // 缺的 * 补在「又」前；圈注先补，所以 * 的位置往后挪了一个圈注的长度
    const after = source.replace("#甲", "#(增)#甲");
    const starred = after.slice(0, after.indexOf("又")) + "*" + after.slice(after.indexOf("又"));
    expect(saves.map((save) => [save.content, save.reason, save.changes.map((change) => change.event)])).toEqual([
      [starred, undefined, ["input.ring-confirm", "input.star-confirm"]],
      [both, "format", []],
    ]);
    expect(saves[0]!.changes.map((change) => change.ops)).toEqual([
      [{ from: source.indexOf("#甲"), to: source.indexOf("#甲"), insert: "#(增)" }],
      [{ from: after.indexOf("又"), to: after.indexOf("又"), insert: "*" }],
    ]);
    expect(editor.value).toBe(both);
    expect([rings().filter((ring) => ring.tagName === "BUTTON").length, container.querySelectorAll("[data-scan-hint]").length, matrixRings().length,
      container.querySelectorAll("[data-cell-hint-star]").length]).toEqual([0, 0, 0, 0]);
    expect(toast.success).toHaveBeenLastCalledWith("@1 已格式化（先确认 1 处圈注；补上 1 处缺的 *；流式＋均式排版、括号归一、字头独占一行）并保存 0001.gj");
  });

  it("圈注和缺 * 的预览都有时，也与逐个左键点完相同：先点完圈注、再从上到下点完缺 * 的标记", async () => {
    // 第 1 大列：增、二 叠在字头 甲 上，注文里缺一个 *；第 2 大列：三 在字头 丁 上，注文里也缺一个 *
    const both = format("@1\n\n#(增)(二)甲\n乙乙乙*又乙乙乙$\n#(三)丁\n戊戊戊*又戊戊戊\n");
    const source = uncircled(both).replace("(二)", "").replaceAll("*", ""); // 叠放的下圈不带 #，要另外去掉
    expect(source.includes("#(")).toBe(false);
    await openPage(source, both);
    /** 原图上还待补的圈 */
    const waiting = () => rings().filter((ring) => ring.tagName === "BUTTON" && !ring.title.includes("已补上空的 #()"));
    const stars = () => [...container.querySelectorAll<HTMLButtonElement>("[data-scan-hint]")];
    expect([waiting().length, stars().length]).toEqual([3, 2]);
    /** 逐个点：先圈注、后缺 * 的标记 */
    const clickAll = async (text: string) => {
      let current = text;
      for (let guard = 0; guard < 30; guard++) {
        const next = waiting()[0] ?? stars()[0];
        if (!next) return current;
        insertText.mockClear();
        await act(async () => next.click());
        const [at, insert] = insertText.mock.calls[0];
        current = current.slice(0, at) + insert + current.slice(at);
        await act(async () => editor.onChange(current));
      }
      throw new Error("点不完");
    };
    const clicked = await clickAll(source);
    expect([waiting().length, stars().length]).toEqual([0, 0]);
    await act(async () => root!.unmount()); // 卸载时的送出不落到下一轮
    await openPage(source, both);
    await flush();
    saves.length = 0;
    await act(async () => button("格式化").click());
    await saved();
    expect(saves[0]!.reason).toBeUndefined();
    expect(saves[0]!.content).toBe(clicked);
    expect(saves[0]!.changes.map((change) => change.event)).toEqual(["input.ring-confirm", "input.ring-confirm", "input.ring-confirm", "input.star-confirm", "input.star-confirm"]);
    expect(editor.value).toBe(both);
    expect([waiting().length, stars().length]).toEqual([0, 0]);
  });

  it("页尾的圈（字头在下一页）：两处接在页尾，上下各一行；别的本来就是标准写法，所以只写一次盘", async () => {
    const tail = format(`@1\n\n#甲\n${"乙".repeat(18)}\n${"乙".repeat(18)}\n#(十九)\n#(增)\n`);
    const source = tail.replace("#(十九)\n", "").replace("#(增)\n", "");
    expect(format(source)).toBe(source);
    await openPage(source, tail);
    expect(previews()).toEqual([["pending", "pending"], 2, 2]);
    await act(async () => button("格式化").click());
    await saved();
    expect(saves).toHaveLength(1);
    expect(saves[0]!.changes.map((change) => change.ops)).toEqual([
      [{ from: source.length, to: source.length, insert: "#(十九)\n" }],
      [{ from: source.length + "#(十九)\n".length, to: source.length + "#(十九)\n".length, insert: "#(增)\n" }],
    ]);
    expect(saves[0]!.reason).toBeUndefined();
    expect(history(source).kinds).toEqual(["baseline", "edit input.ring-confirm", "edit input.ring-confirm"]);
    expect(editor.value).toBe(tail);
    expect(previews()).toEqual([["done", "done"], 0, 0]);
    expect(toast.success).toHaveBeenLastCalledWith("@1 已格式化（先确认 2 处圈注）并保存 0001.gj");
  });

  it("快捷键 Ctrl-⌥-F 与按钮是同一个入口：同样先确认圈注预览", async () => {
    await openPage(draft, standard);
    await act(async () => editor.onFormat!());
    await saved();
    expect(sent()).toEqual([[accepted, undefined, confirmed], [standard, "format", []]]);
    expect(previews()).toEqual([["done", "done", "done"], 0, 0]);
  });

  it("没有未录的圈注、已是标准写法：照旧只提示，不写盘", async () => {
    await openPage(standard, standard);
    expect(previews()).toEqual([["done", "done", "done"], 0, 0]);
    await act(async () => button("格式化").click());
    await saved();
    expect(saves).toEqual([]);
    expect(toast.success).toHaveBeenLastCalledWith("@1 已是标准写法，无需格式化");
  });

  it("没写上：不报成功，确认与格式化的结果都留在编辑器里等重试；重试成功后历史里是一次整篇改写", async () => {
    saveBehavior = "fail";
    await openPage(draft, standard);
    await act(async () => button("格式化").click());
    await saved();
    // 补圈注那一步没写上，格式化的全文接着排进去，也各试了一次；改动都还挂在缓冲里
    expect(sent()).toEqual([[accepted, undefined, confirmed], [standard, "format", confirmed]]);
    expect(editor.value).toBe(standard);
    expect(toast.success).not.toHaveBeenCalled();
    expect(container.textContent).toContain("未保存：磁盘已满");
    // 一秒后重试。改动施行出来的是补了圈注、还没格式化的文本，与全文对不上，
    // 服务端记一份全文、标明来自格式化
    saveBehavior = "ok";
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    await saved();
    expect(saves).toHaveLength(3);
    expect(sent().at(-1)).toEqual([standard, "format", confirmed]);
    const last = saves[2]!;
    const records = planHistory({ disk: draft, content: last.content, changes: last.changes, reason: last.reason, lastHash: null, now: 2 });
    expect(records.map((record) => (record.k === "text" ? `text ${record.reason}` : record.k))).toEqual(["baseline", "text format"]);
    expect(replayHistory(records.map((record) => JSON.stringify(record))).at(-1)!.text).toBe(standard);
    expect(container.textContent).toContain("与数据集一致");
    expect(previews()).toEqual([["done", "done", "done"], 0, 0]);
  });
  it("页尾排不进版面：补圈注、格式化、截断三步各写各的盘；历史里依次是逐处的圈注、整篇 format、input.format-truncate", async () => {
    // 标准写法之后还有九条大列的正文
    const long = standard + "#庚\n" + "辛".repeat(414) + "\n";
    const source = uncircled(long).replace("(增)", "");
    await openPage(source, long);
    expect(container.querySelectorAll(".m-band").length).toBeGreaterThan(8);
    await act(async () => button("格式化").click());
    await saved();
    const acceptedLong = source.replace("#甲", "#(九)#(增)#甲").replace("#丁", "#(十二)#丁");
    const formattedLong = format(acceptedLong);
    const cut = truncateOverflow(formattedLong, KANGXI_DATASET.layout)!;
    expect(cut.bands).toBeGreaterThan(9);
    expect(sent()).toEqual([
      [acceptedLong, undefined, confirmed],
      [formattedLong, "format", []],
      [cut.text, undefined, ["input.format-truncate"]],
    ]);
    expect(history(source).kinds).toEqual(["baseline", ...confirmed.map((event) => `edit ${event}`), "text format", "edit input.format-truncate"]);
    expect(editor.value).toBe(cut.text);
    expect(container.querySelectorAll(".m-band")).toHaveLength(8);
    expect(toast.success).toHaveBeenLastCalledWith(
      `@1 已格式化（先确认 3 处圈注；流式＋均式排版、括号归一、字头独占一行；${overflowNote(cut)}）并保存 0001.gj`);
  });

  it("补圈注的写盘还没回来时用户又改了缓冲：格式化不往下做，新改的文本留着；再点一次接着做完", async () => {
    saveBehavior = "hang";
    await openPage(draft, standard);
    await act(async () => button("格式化").click());
    await saved();
    expect(sent()).toEqual([[accepted, undefined, confirmed]]); // 补圈注的那次写盘悬着
    const typed = accepted.replace("乙乙\n乙乙", "乙乙\n丙乙");
    saveBehavior = "ok";
    await act(async () => editor.onChange(typed));
    for (const go of held.splice(0)) await act(async () => go());
    await saved();
    expect(sent().at(-1)).toEqual([typed, undefined, []]);
    expect(editor.value).toBe(typed); // 既没被格式化，也没被手里的旧全文盖掉
    expect(toast.success).not.toHaveBeenCalled();
    // 再点一次：圈注都已录上，只剩格式化
    saves.length = 0;
    await act(async () => button("格式化").click());
    await saved();
    expect(sent()).toEqual([[format(typed), "format", []]]);
    expect(editor.value).toBe(format(typed));
  });
});
