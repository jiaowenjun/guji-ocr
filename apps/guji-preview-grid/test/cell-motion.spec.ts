// @vitest-environment jsdom
// 编辑器按字格移动：←/→ 跳过不占格的源字符（标点、【】〔〕、#、注释、空行）；
// Ctrl-B/F 不绑定，保持原生逐字符以便精细定位。
// CM 在模块加载时读平台，伪装 macOS 再导入——确认 mac 键名解析下 Ctrl-B/F 同样不被截下。
import { afterEach, describe, expect, it, vi } from "vitest";

vi.hoisted(() => {
  Object.defineProperty(navigator, "platform", { value: "MacIntel", configurable: true });
});

import { EditorSelection } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { gujiKeymap } from "@/components/editor/keymap";

const views: EditorView[] = [];
afterEach(() => {
  for (const v of views.splice(0)) v.destroy();
});

/** 文档中 | 标出光标 */
function makeView(marked: string): EditorView {
  const at = marked.indexOf("|");
  const view = new EditorView({
    doc: marked.replace("|", ""),
    selection: { anchor: at },
    parent: document.body,
    extensions: [gujiKeymap],
  });
  views.push(view);
  return view;
}

/** 派发 keydown；返回是否被键位处理（CM keymap 处理即 preventDefault） */
function key(view: EditorView, k: string, init: KeyboardEventInit = {}): boolean {
  const event = new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...init });
  view.contentDOM.dispatchEvent(event);
  return event.defaultPrevented;
}

/** 当前文档，| 标出光标 */
function marked(view: EditorView): string {
  const doc = view.state.doc.toString();
  const { head } = view.state.selection.main;
  return doc.slice(0, head) + "|" + doc.slice(head);
}

/** 连按 n 次，记下每次落点前的那个码点 */
function stops(view: EditorView, k: string, n: number, init: KeyboardEventInit = {}): string[] {
  const out: string[] = [];
  for (let i = 0; i < n; i++) {
    key(view, k, init);
    out.push([...view.state.sliceDoc(0, view.state.selection.main.head)].at(-1) ?? "");
  }
  return out;
}

describe("←/→ 按字格移动", () => {
  it("→ 越过书名号，落在下一个字之后（需求示例）", () => {
    const view = makeView("@0001\n【唐韻|】【集韻】【韻會】\n");
    key(view, "ArrowRight");
    expect(marked(view)).toBe("@0001\n【唐韻】【集|韻】【韻會】\n");
  });

  it("← 越过书名号，落在前一个字之后", () => {
    const view = makeView("@0001\n【唐韻】【集|韻】\n");
    key(view, "ArrowLeft");
    expect(marked(view)).toBe("@0001\n【唐韻|】【集韻】\n");
  });

  it("整行逐字前进、后退：每次一个字，越过逗号与代理对", () => {
    const view = makeView("@0001\n|【正韻】𠀤普駕切，音怕。\n");
    expect(stops(view, "ArrowRight", 7)).toEqual([..."正韻𠀤普駕切音"]);
    expect(stops(view, "ArrowLeft", 6)).toEqual([..."切駕普𠀤韻正"]);
  });

  it("行尾标点后 → 越过空行，直接到下一行首字之后", () => {
    const view = makeView("@0001\n音怕。|\n\n【集韻】佗\n");
    key(view, "ArrowRight");
    expect(marked(view)).toBe("@0001\n音怕。\n\n【集|韻】佗\n");
    key(view, "ArrowLeft");
    expect(marked(view)).toBe("@0001\n音怕|。\n\n【集韻】佗\n");
  });

  it("页声明、注释、字头 # 不是单位；圈注 #(…) 整体一格", () => {
    const view = makeView("|@0001\n#(十一)𡴋 // 注\n#丂\n");
    expect(stops(view, "ArrowRight", 3)).toEqual([")", "𡴋", "丂"]);
    expect(stops(view, "ArrowLeft", 2)).toEqual(["𡴋", ")"]);
  });

  it("光标在合字内部时 → 不原地空按", () => {
    const view = makeView("@0001\n#(十|一)𡴋\n");
    key(view, "ArrowRight");
    expect(marked(view)).toBe("@0001\n#(十一)𡴋|\n");
  });

  it("空位 *、全角空格、○ 都是字格", () => {
    const view = makeView("@0001\n|甲*　○，乙\n");
    expect(stops(view, "ArrowRight", 5)).toEqual([..."甲*　○乙"]);
  });

  it("行首半角空格逐个占格；行尾空白不占格", () => {
    const view = makeView("@0001\n甲|  \n  乙\n");
    expect(stops(view, "ArrowRight", 3)).toEqual([" ", " ", "乙"]);
  });

  it("前后已无字格时不拦截，交还 CM 默认逐字符移动", () => {
    expect(key(makeView("@0001\n甲|。\n"), "ArrowRight")).toBe(false);
    expect(key(makeView("@0001|\n甲\n"), "ArrowLeft")).toBe(false);
  });

  it("选区非空时 ←/→ 收拢到对应端", () => {
    const view = makeView("|@0001\n甲，乙丙\n");
    view.dispatch({ selection: EditorSelection.range(6, 9) });
    key(view, "ArrowRight");
    expect(marked(view)).toBe("@0001\n甲，乙|丙\n");
    view.dispatch({ selection: EditorSelection.range(6, 9) });
    key(view, "ArrowLeft");
    expect(marked(view)).toBe("@0001\n|甲，乙丙\n");
  });

  it("Shift-←/→ 不拦截，仍由 CM 默认逐字符扩选", () => {
    const view = makeView("@0001\n【唐韻|】【集韻】\n");
    expect(key(view, "ArrowRight", { shiftKey: true })).toBe(false);
    expect(key(view, "ArrowLeft", { shiftKey: true })).toBe(false);
    expect(marked(view)).toBe("@0001\n【唐韻|】【集韻】\n");
  });
});

describe("Ctrl-B / Ctrl-F 保持原生逐字符", () => {
  it("不被键位截下，交给 WKWebView 原生 emacs 移动", () => {
    const view = makeView("@0001\n【唐韻|】【集韻】\n");
    expect(key(view, "f", { ctrlKey: true })).toBe(false);
    expect(key(view, "b", { ctrlKey: true })).toBe(false);
    expect(marked(view)).toBe("@0001\n【唐韻|】【集韻】\n");
  });
});
