// @vitest-environment jsdom
// 编辑器键位回归：Ctrl-J 并行（保留占位空格）。Option 快捷键与输入法见 alt-input.spec.ts。
import { afterEach, describe, expect, it } from "vitest";
import { EditorView } from "@codemirror/view";
import { gujiKeymap } from "@/components/editor/keymap";

function makeView(doc: string): EditorView {
  return new EditorView({ doc, parent: document.body, extensions: [gujiKeymap] });
}

/** 派发真实 keydown 到 contentDOM（CM keymap 监听此事件） */
function key(view: EditorView, k: string, init: KeyboardEventInit = {}) {
  view.contentDOM.dispatchEvent(
    new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...init }),
  );
}

const ctrlJ = (view: EditorView) => key(view, "j", { ctrlKey: true });
const doc = (view: EditorView) => view.state.doc.toString();

const views: EditorView[] = [];
const track = (view: EditorView) => (views.push(view), view);

afterEach(() => {
  for (const v of views.splice(0)) v.destroy();
});

describe("emacs 键位：Ctrl-J 并行", () => {
  it("Ctrl-J 合并下一行", () => {
    const view = track(makeView("一行字\n二行字\n"));
    ctrlJ(view);
    expect(doc(view)).toBe("一行字二行字\n");
  });

  it.each([
    ["甲　\n乙", "甲　乙"],
    ["甲\n　乙", "甲　乙"],
    ["甲　\n　乙", "甲　　乙"],
    ["甲\u00a0\n\u2009乙", "甲\u00a0\u2009乙"],
    ["甲*\n*乙", "甲**乙"],
    ["甲　 \t\n \t　乙", "甲　*　乙"],
    ["甲 \t\n \t乙", "甲*乙"],
    ["甲\n  乙", "甲**乙"],
    ["甲\n  ", "甲**"],
    ["  \n  乙", "  **乙"],
  ])("Ctrl-J 保留占位空格：%j", (source, expected) => {
    const view = track(makeView(source));
    ctrlJ(view);
    expect(doc(view)).toBe(expected);
  });
});
