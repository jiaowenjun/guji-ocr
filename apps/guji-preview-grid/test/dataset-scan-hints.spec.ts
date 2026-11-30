// @vitest-environment jsdom
// 真实 DatasetView → IR → 原图空格对齐 → 编辑器与原图两侧的提示；只替换编辑器输入和无布局能力的外壳。
// 独立于 dataset-preview.spec.ts：原图字格的识别结果按图片名缓存在模块里，那边先前用例存下的旧格式结果
// 没有锚点行字段，会让这里拿不到提示。
// 「格式化先补上缺 * 的预览」那一组里 /dataset/save 模拟服务端写盘，保存请求留给服务端的历史规则核对。
import { act, createElement, useImperativeHandle, type ComponentProps, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { toast } from "sonner";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DatasetView } from "../src/components/dataset/DatasetView";
import type { GujiEditor } from "../src/components/editor/GujiEditor";
import type { ScanGrid } from "../src/components/dataset/scan-grid";
import type { SaveRequest } from "../src/components/dataset/autosave";
import { formatDocument } from "../src/components/dataset/format-document";
import { KANGXI_DATASET, parseKangxiDocument } from "../src/datasets/kangxi";
import { layout3 } from "../src/ir/layout3";
import { planHistory, replayHistory, textHash } from "../scripts/dataset-save-plugin";
import { loadScanImages, gridFor } from "./helpers/scan-grid-fixture";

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
/** 发出的保存请求（按先后）；saveBehavior 是服务端对它的处置 */
const saves: SaveRequest[] = [];
let saveBehavior: "ok" | "fail" = "ok";
let root: Root | null = null;
let container: HTMLDivElement;

const scanHints = () => [...container.querySelectorAll<HTMLElement>("[data-scan-hint]")];
const matrixHints = () => [...container.querySelectorAll<HTMLElement>("[data-cell-hint]")];
const button = (label: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent === label)!;
// 翻页按钮经工具栏插槽渲染在校对区之外
const pageButton = (label: string) => document.querySelector<HTMLButtonElement>(`[aria-label="${label}"]`)!;
let opened = 0;
/** 等原图字格识别的防抖请求（切页后同样要等） */
const settle = async () => { await act(async () => { await vi.advanceTimersByTimeAsync(250); }); await loadScanImages(container); };
/** 打开若干页：source 是数据集里的 .gj，原图字格检测与 reference（缺省即 source）一致 */
async function openPages(list: Array<{ source: string; reference?: string }>) {
  // 每页换一个图片名：识别结果按图片名缓存在模块里，同一页会沿用上一条用例的结果。
  books.clear();
  for (const [k, { source, reference = source }] of list.entries()) {
    books.set(k + 1, { image: `p${++opened}.jpg`, source, grid: gridFor(layout3(parseKangxiDocument(reference))[0]) });
  }
  const toolbar = document.createElement("div");
  toolbar.id = "app-toolbar-slot";
  container = document.createElement("div");
  document.body.append(toolbar, container);
  root = createRoot(container);
  await act(async () => root!.render(createElement(DatasetView)));
  await settle(); // 挂载时那次防抖请求
  expect(container.querySelectorAll("[data-scan-band]")).toHaveLength(8);
}
const openPage = (source: string) => openPages([{ source }]);
const rightClick = (el: HTMLElement) => el.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 2 }));

beforeEach(() => {
  revealPosition.mockReset().mockImplementation((position: number) => editor.onCursor?.(position));
  insertText.mockReset();
  saves.length = 0; saveBehavior = "ok";
  localStorage.clear();
  vi.clearAllMocks();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/dataset/page-tool") {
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

describe("原图空格 → 缺 * 提示（数据集校对区）", () => {
  it("转写与原图一致时没有提示；删去一个 * 后三处都标出，点原图侧或渲染图侧即补上", async () => {
    const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n";
    await openPage(reference);
    expect(scanHints()).toEqual([]);
    expect(matrixHints()).toEqual([]);
    expect(editor.hints).toEqual([]);
    /** 渲染图上各字格的字（阅读序）：版面的样子 */
    const cells = () => [...container.querySelectorAll(".m-cell")].map((cell) => cell.textContent);
    const original = cells();
    expect(original).toEqual(["乙", "乙", "乙", " ", "又", "乙", "乙", "乙"]);

    const edited = reference.replace("*", "");
    await act(async () => editor.onChange(edited));
    const at = edited.indexOf("又");
    expect(scanHints().map((mark) => mark.dataset.scanHint)).toEqual(["certain"]);
    expect(editor.hints).toEqual([{ id: "0:1:5", pos: at, insert: "*", title: scanHints()[0].title, uncertain: false }]);
    expect(scanHints()[0].title).toContain("右起第1大列 · 右小列 · 第6行");
    // 渲染图按补上 * 之后排：标记盖在 * 自己的格上（最右大列的右小列第 6 行 = 版框第 16 列），格里的 * 就是补上之后
    // 这里的样子；「又」被挤到左小列顶上——版面与原图那份转写一模一样，说明相同
    expect(matrixHints().map((mark) => [mark.dataset.cellHint, mark.dataset.cellHintKey])).toEqual([["certain", "0:1:5"]]);
    expect([matrixHints()[0].textContent, matrixHints()[0].className, matrixHints()[0].style.gridColumn, matrixHints()[0].style.gridRow])
      .toEqual(["*", "m-cell-hint m-cell-hint-star", "16 / 17", "6 / 7"]);
    expect(matrixHints()[0].title).toBe(scanHints()[0].title);
    expect(cells()).toEqual(original);

    await act(async () => scanHints()[0].click());
    expect(insertText.mock.calls).toEqual([[at, "*"]]);
    await act(async () => matrixHints()[0].click());
    expect(insertText.mock.calls).toEqual([[at, "*"], [at, "*"]]);
    expect(editor.value).toBe(edited); // 组件不替用户改文本，只把命令交给编辑器
    // 真补上之后：提示消失，版面一格不动（预览时就已经是补上之后的样子）
    await act(async () => editor.onChange(reference));
    expect([scanHints(), matrixHints(), editor.hints]).toEqual([[], [], []]);
    expect(cells()).toEqual(original);
  });

  it("字格开关不影响三处提示：格线开或关，原图侧、渲染图侧与编辑器侧的标记照旧", async () => {
    const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n";
    await openPage(reference);
    await act(async () => editor.onChange(reference.replace("*", "")));
    expect(scanHints()).toHaveLength(1);
    await act(async () => button("字格关").click());
    expect(container.querySelector(".scan-cell-rule")).not.toBeNull();
    expect(scanHints()).toHaveLength(1);
    expect(editor.hints).toHaveLength(1);
    expect(matrixHints()).toHaveLength(1);
    await act(async () => button("字格开").click());
    expect(container.querySelector(".scan-cell-rule")).toBeNull();
    expect(scanHints()).toHaveLength(1);
    expect(matrixHints()).toHaveLength(1);
  });

  it("落点不确定的提示：三处都是浅色并写明不能确定，左键在区间开头补上", async () => {
    const reference = "@1\n\n#甲\n乙乙*乙乙\n#乙\n丙\n";
    await openPage(reference);
    const edited = reference.replace("*", "乙乙");
    await act(async () => editor.onChange(edited));
    const [mark] = scanHints();
    expect(mark!.dataset.scanHint).toBe("uncertain");
    expect(mark!.title).toContain("落点在此区间内不能确定");
    const [hint] = editor.hints!;
    expect(hint).toMatchObject({ id: "0:1:4", insert: "*", uncertain: true });
    expect(edited.slice(hint!.pos, hint!.pos + 1)).toBe("乙");
    expect(matrixHints().map((cell) => cell.dataset.cellHint)).toEqual(["uncertain"]);
    expect(matrixHints()[0].title).toBe(mark!.title);
    // 照样是 * 自己的一格，格里的 * 颜色浅
    expect([matrixHints()[0].textContent, matrixHints()[0].className]).toEqual(["*", "m-cell-hint m-cell-hint-star m-cell-hint-uncertain"]);

    await act(async () => mark!.click());
    expect(insertText.mock.calls).toEqual([[hint!.pos, "*"]]);
    expect(editor.value).toBe(edited);
  });

  it("渲染图侧：右键删除提示，三处一起消失、不动文本", async () => {
    const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n";
    await openPages([{ source: reference.replace("*", ""), reference }]);
    expect(matrixHints()).toHaveLength(1);

    await act(async () => rightClick(matrixHints()[0]));
    expect(matrixHints()).toEqual([]);
    expect(scanHints()).toEqual([]);
    expect(editor.hints).toEqual([]);
    expect(insertText).not.toHaveBeenCalled();
    expect(container.textContent).toContain(".gj 编辑器 · @1 · 与数据集一致");
  });

  it("右键删除提示：三处一起消失、不动文本，继续编辑不再出现；换页后恢复显示", async () => {
    const reference = "@1\n\n#甲\n乙乙乙*又乙乙乙\n", next = "@2\n\n#乙\n丙丙丙*又丙丙丙\n";
    await openPages([{ source: reference.replace("*", ""), reference }, { source: next.replace("*", ""), reference: next }]);
    expect(scanHints()).toHaveLength(1);
    expect(editor.hints).toHaveLength(1);
    expect(matrixHints()).toHaveLength(1);

    // 原图侧右键
    await act(async () => rightClick(scanHints()[0]));
    expect(scanHints()).toEqual([]);
    expect(editor.hints).toEqual([]);
    expect(matrixHints()).toEqual([]);
    expect(container.textContent).toContain(".gj 编辑器 · @1 · 与数据集一致"); // 没有改动文本

    // 继续编辑：同一原图格不再报
    await act(async () => editor.onChange(reference.replace("*", "").replace("甲", "丁")));
    expect(editor.value).toContain("#丁");
    expect(editor.hints).toEqual([]);
    expect(matrixHints()).toEqual([]);

    // 编辑器侧右键（第二页）：标记把提示交还编辑器的回调
    await act(async () => pageButton("下一页").click());
    await settle();
    expect(container.textContent).toContain(".gj 编辑器 · @2");
    expect(editor.hints).toHaveLength(1);
    expect(matrixHints()).toHaveLength(1);
    await act(async () => editor.onDismissHint!(editor.hints![0]));
    expect(scanHints()).toEqual([]);
    expect(editor.hints).toEqual([]);
    expect(matrixHints()).toEqual([]);

    // 换页即清：回到第一页，提示重新出现
    await act(async () => pageButton("上一页").click());
    await settle();
    expect(container.textContent).toContain(".gj 编辑器 · @1");
    expect(scanHints()).toHaveLength(1);
    expect(editor.hints).toHaveLength(1);
    expect(matrixHints()).toHaveLength(1);
  });
});

describe("点格式化：先把缺 * 的预览补上，再格式化", () => {
  const format = (source: string) => formatDocument(source, KANGXI_DATASET.layout).text;
  /** 两条大列各缺一个 *：右起第 1 大列字头 甲、第 2 大列字头 乙，「又」前各空一格 */
  const standard = format("@1\n\n#甲\n乙乙乙*又乙乙乙$\n#乙\n丙丙丙*又丙丙丙\n");
  const starless = standard.replaceAll("*", "");
  /** 在草稿的两个「又」前各补一个 *（点标记补的位置，也就是确认之后、格式化之前的文本）：* 落在后一列的列首。
   *  格式化把它归到前一列的列尾，版面不变——结果就是 standard */
  const starred = starless.replace("又", "*又").replace("又丙", "*又丙");
  const confirmed = ["input.star-confirm", "input.star-confirm"];
  /** 等保存的应答落地 */
  const saved = () => act(async () => { await vi.advanceTimersByTimeAsync(0); });
  /** 发出的保存请求：全文、来源、逐处改动的事件名 */
  const sent = () => saves.map((save) => [save.content, save.reason, save.changes.map((change) => change.event)]);
  /** 三处的缺 * 标记：原图、渲染图、编辑器 */
  const marks = () => [scanHints().length, matrixHints().length, editor.hints?.length ?? 0];
  /** 发出的保存请求按服务端的规则各记下什么，以及逐条重放出的全文 */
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
  const open = async (source: string, reference = standard) => {
    if (root) await act(async () => root!.unmount());
    await openPages([{ source, reference }]);
  };

  it("两处都补上，写一次盘；格式化在补上之后的文本上做（* 归到前一列的列尾），再写一次。历史里是两条 input.star-confirm", async () => {
    expect(format(standard)).toBe(standard);
    expect(format(starred)).toBe(standard);
    await open(starless);
    expect(marks()).toEqual([2, 2, 2]);
    await act(async () => button("格式化").click());
    await saved();
    const first = starless.indexOf("又"), second = starless.indexOf("又", first + 1);
    expect(sent()).toEqual([[starred, undefined, confirmed], [standard, "format", []]]);
    expect(saves[0]!.changes.map((change) => change.ops)).toEqual([
      [{ from: first, to: first, insert: "*" }],
      [{ from: second + 1, to: second + 1, insert: "*" }], // 前面已经补了一个
    ]);
    expect(history(starless)).toEqual({
      kinds: ["baseline", "edit input.star-confirm", "edit input.star-confirm", "text format"],
      texts: [starless, starless.slice(0, first) + "*" + starless.slice(first), starred, standard],
    });
    expect(editor.value).toBe(standard);
    expect(marks()).toEqual([0, 0, 0]);
    expect(container.textContent).toContain("与数据集一致");
    expect(toast.success).toHaveBeenLastCalledWith("@1 已格式化（先补上 2 处缺的 *；流式＋均式排版、括号归一、字头独占一行）并保存 0001.gj");
    // 不是点提示：编辑器没收到插入命令，逐个左键的 input.hint 也没有混进来
    expect(insertText).not.toHaveBeenCalled();
    expect(JSON.stringify(saves)).not.toContain("input.hint");
  });

  it("草稿页首页尾多着空行：先补 * 写一次盘，再格式化、又写一次；两次各记各的", async () => {
    const messy = `\n${starless}\n\n`; // 页首多一个空行、页尾多两个空行
    expect(format(messy)).not.toBe(messy);
    expect(format(`\n${starred}\n\n`)).toBe(standard); // 补上之后格式化：去掉首尾空行，* 归到前一列的列尾
    await open(messy);
    expect(marks()).toEqual([2, 2, 2]);
    await act(async () => button("格式化").click());
    await saved();
    const first = messy.indexOf("又"), second = messy.indexOf("又", first + 1);
    expect(saves[0]!.changes.map((change) => change.ops)).toEqual([
      [{ from: first, to: first, insert: "*" }],
      [{ from: second + 1, to: second + 1, insert: "*" }],
    ]);
    expect(sent()).toEqual([[`\n${starred}\n\n`, undefined, confirmed], [standard, "format", []]]);
    expect(history(messy).kinds).toEqual(["baseline", "edit input.star-confirm", "edit input.star-confirm", "text format"]);
    expect(history(messy).texts.at(-1)).toBe(standard);
    expect(editor.value).toBe(standard);
    expect(marks()).toEqual([0, 0, 0]);
    expect(toast.success).toHaveBeenLastCalledWith("@1 已格式化（先补上 2 处缺的 *；流式＋均式排版、括号归一、字头独占一行）并保存 0001.gj");
    // 再点一次：没有要补的了，也已是标准写法
    saves.length = 0;
    await act(async () => button("格式化").click());
    await saved();
    expect(saves).toEqual([]);
    expect(toast.success).toHaveBeenLastCalledWith("@1 已是标准写法，无需格式化");
  });

  it("落点拿不准的照左键补在候选区间的开头，通知里提醒核对", async () => {
    const reference = "@1\n\n#甲\n乙乙*乙乙\n#乙\n丙\n";
    const source = reference.replace("*", "乙乙");
    await open(source, reference);
    const [hint] = editor.hints!;
    expect(hint).toMatchObject({ insert: "*", uncertain: true });
    await act(async () => button("格式化").click());
    await saved();
    expect(saves[0]!.changes.map((change) => change.ops)).toEqual([[{ from: hint!.pos, to: hint!.pos, insert: "*" }]]);
    expect(saves[0]!.content).toBe(source.slice(0, hint!.pos) + "*" + source.slice(hint!.pos));
    expect(toast.success).toHaveBeenLastCalledWith(expect.stringContaining("先补上 1 处缺的 *（1 处落点拿不准，请核对位置）"));
  });

  it("一处缺两个 *：三处只画一个标记，格式化一次补两个，通知里算一处", async () => {
    const twin = "@1\n\n#甲\n乙乙**乙乙\n";
    const source = twin.replaceAll("*", "");
    await open(source, twin);
    expect(marks()).toEqual([1, 1, 1]);
    expect(editor.hints![0]).toMatchObject({ insert: "**", uncertain: false });
    await act(async () => button("格式化").click());
    await saved();
    expect(saves[0]!.changes.map((change) => change.ops)).toEqual([[{ from: source.indexOf("乙") + 2, to: source.indexOf("乙") + 2, insert: "**" }]]);
    expect(saves[0]!.content).toBe(twin);
    expect(marks()).toEqual([0, 0, 0]);
    expect(toast.success).toHaveBeenLastCalledWith(expect.stringContaining("先补上 1 处缺的 *"));
  });

  it("右键删除过的预览不算数：格式化不补它", async () => {
    await open(starless);
    await act(async () => rightClick(scanHints()[1])); // 第 2 大列的那一处：不要这个提示
    expect(marks()).toEqual([1, 1, 1]);
    await act(async () => button("格式化").click());
    await saved();
    const one = starless.slice(0, starless.indexOf("又")) + "*" + starless.slice(starless.indexOf("又"));
    expect(sent()[0]).toEqual([one, undefined, confirmed.slice(0, 1)]);
    expect(editor.value.includes("*又丙")).toBe(false);
    expect(marks()).toEqual([0, 0, 0]);
    expect(toast.success).toHaveBeenLastCalledWith(expect.stringContaining("先补上 1 处缺的 *"));
  });

  it("快捷键 Ctrl-⌥-F 与按钮是同一个入口：同样先补上", async () => {
    await open(starless);
    await act(async () => editor.onFormat!());
    await saved();
    expect(sent()).toEqual([[starred, undefined, confirmed], [standard, "format", []]]);
    expect(editor.value).toBe(standard);
    expect(marks()).toEqual([0, 0, 0]);
  });

  it("没有缺 * 的预览、已是标准写法：照旧只提示，不写盘", async () => {
    await open(standard);
    expect(marks()).toEqual([0, 0, 0]);
    await act(async () => button("格式化").click());
    await saved();
    expect(saves).toEqual([]);
    expect(toast.success).toHaveBeenLastCalledWith("@1 已是标准写法，无需格式化");
  });

  it("与逐个左键点完相同：点「格式化」补出来的文本等于在原图上从上到下一个一个点出来的", async () => {
    const fuzzy = "@1\n\n#甲\n乙乙*乙乙\n#乙\n丙\n";
    const cases: Array<{ source: string; reference: string; marks: number }> = [
      { source: starless, reference: standard, marks: 2 },
      { source: `\n${starless}\n`, reference: standard, marks: 2 },
      { source: fuzzy.replace("*", "乙乙"), reference: fuzzy, marks: 1 },
    ];
    for (const [k, page] of cases.entries()) {
      await open(page.source, page.reference);
      expect(marks(), `用例 ${k}`).toEqual([page.marks, page.marks, page.marks]);
      // 逐个点：点原图上最上面的标记，把命令落进缓冲
      let clicked = page.source;
      for (let guard = 0; guard < 20; guard++) {
        const next = scanHints()[0];
        if (!next) break;
        insertText.mockClear();
        await act(async () => next.click());
        const [at, insert] = insertText.mock.calls[0];
        clicked = clicked.slice(0, at) + insert + clicked.slice(at);
        await act(async () => editor.onChange(clicked));
      }
      expect(marks(), `用例 ${k}`).toEqual([0, 0, 0]);
      await open(page.source, page.reference);
      saves.length = 0;
      await act(async () => button("格式化").click());
      await saved();
      expect(saves[0]!.reason, `用例 ${k}`).toBeUndefined();
      expect(saves[0]!.content, `用例 ${k}`).toBe(clicked);
      expect(marks(), `用例 ${k}`).toEqual([0, 0, 0]);
    }
  });
});
