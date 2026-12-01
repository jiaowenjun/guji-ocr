import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Autosave, createDraftStore, type DraftStore, type SaveRequest } from "../src/components/dataset/autosave";
import type { DocChange } from "../src/components/editor/changes";

const op = (event: string | null, from: number, to: number, insert: string): DocChange => ({ ops: [{ from, to, insert }], event, t: 1 });
const type = (from: number, to: number, insert: string) => op("input.type", from, to, insert);

function memoryStore(initial: Record<number, string> = {}) {
  const data = new Map<number, string>(Object.entries(initial).map(([p, t]) => [Number(p), t]));
  const store: DraftStore = {
    load: () => Object.fromEntries(data),
    save: (page, text) => { data.set(page, text); },
    clear: (page) => { data.delete(page); },
  };
  return { store, data };
}

/** 每次写盘都能单独决定何时结束、是否失败 */
function harness(options: { store?: DraftStore | null; retryDelaysMs?: number[]; delayMs?: number } = {}) {
  const sent: SaveRequest[] = [];
  const gates: Array<{ resolve: () => void; reject: (e: Error) => void }> = [];
  const send = vi.fn((request: SaveRequest) => {
    sent.push(request);
    return new Promise<void>((resolve, reject) => gates.push({ resolve, reject }));
  });
  const onBuffer = vi.fn(), onSaved = vi.fn(), onDiscard = vi.fn();
  const autosave = new Autosave({ send, onBuffer, onSaved, onDiscard, delayMs: options.delayMs ?? 400, retryDelaysMs: options.retryDelaysMs, draftStore: options.store });
  return { autosave, sent, send, gates, onBuffer, onSaved, onDiscard };
}

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); });

describe("Autosave：防抖写盘", () => {
  it("改动后先挂起，停止输入满一拍才写盘；写完回到已保存", async () => {
    const h = harness();
    h.autosave.edit(655, "@655\n甲改\n", [type(4, 5, "改")]);
    expect(h.autosave.status(655)).toEqual({ state: "pending" });
    expect(h.onBuffer).toHaveBeenLastCalledWith(655, "@655\n甲改\n");
    await vi.advanceTimersByTimeAsync(399);
    expect(h.send).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(h.send).toHaveBeenCalledTimes(1);
    expect(h.sent[0]).toMatchObject({ page: 655, content: "@655\n甲改\n", changes: [type(4, 5, "改")] });
    expect(h.autosave.status(655)).toEqual({ state: "saving" });
    h.gates[0].resolve();
    await vi.advanceTimersByTimeAsync(0);
    expect(h.onSaved).toHaveBeenLastCalledWith(655, "@655\n甲改\n", null);
    expect(h.autosave.status(655)).toEqual({ state: "saved" });
  });

  it("一拍内的连续改动只写一次盘，改动逐处按顺序带上", async () => {
    const h = harness();
    h.autosave.edit(655, "a", [type(0, 0, "a")]);
    await vi.advanceTimersByTimeAsync(300);
    h.autosave.edit(655, "ab", [type(1, 1, "b")]);
    h.autosave.addChanges(655, [op("input.hint", 2, 2, "*")]);
    await vi.advanceTimersByTimeAsync(399);
    expect(h.send).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(h.send).toHaveBeenCalledTimes(1);
    expect(h.sent[0]).toMatchObject({ content: "ab", changes: [type(0, 0, "a"), type(1, 1, "b"), op("input.hint", 2, 2, "*")] });
  });

  it("文本没变的重复通知不算改动", async () => {
    const h = harness();
    h.autosave.edit(655, "a");
    h.autosave.edit(655, "a", [type(0, 0, "a")]);
    await vi.advanceTimersByTimeAsync(400);
    expect(h.send).toHaveBeenCalledTimes(1);
  });

  it("flush 立即写盘并等到写完；没有未写盘的改动时什么都不发", async () => {
    const h = harness();
    expect(await h.autosave.flush(655)).toBe(true);
    expect(h.send).not.toHaveBeenCalled();
    h.autosave.edit(655, "a");
    const done = h.autosave.flush(655);
    expect(h.send).toHaveBeenCalledTimes(1);
    h.gates[0].resolve();
    expect(await done).toBe(true);
    expect(h.autosave.status(655)).toEqual({ state: "saved" });
  });
});

describe("Autosave：写盘失败", () => {
  it("改动留着，按间隔重试，写上为止", async () => {
    const h = harness({ retryDelaysMs: [1000, 5000] });
    h.autosave.edit(655, "a", [type(0, 0, "a")]);
    await vi.advanceTimersByTimeAsync(400);
    h.gates[0].reject(new Error("dev server 没应答"));
    await vi.advanceTimersByTimeAsync(0);
    expect(h.autosave.status(655)).toEqual({ state: "error", error: "dev server 没应答" });
    expect(h.onSaved).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(999);
    expect(h.send).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(h.send).toHaveBeenCalledTimes(2);
    expect(h.sent[1].changes).toEqual([type(0, 0, "a")]);
    expect(h.autosave.status(655)).toEqual({ state: "saving" });
    h.gates[1].resolve();
    await vi.advanceTimersByTimeAsync(0);
    expect(h.autosave.status(655)).toEqual({ state: "saved" });
  });

  it("重试次数用完就停，等下一次改动或手动保存", async () => {
    const h = harness({ retryDelaysMs: [1000] });
    h.autosave.edit(655, "a", [type(0, 0, "a")]);
    await vi.advanceTimersByTimeAsync(400);
    h.gates[0].reject(new Error("x"));
    await vi.advanceTimersByTimeAsync(1000);
    h.gates[1].reject(new Error("x"));
    await vi.advanceTimersByTimeAsync(60000);
    expect(h.send).toHaveBeenCalledTimes(2);
    expect(h.autosave.status(655)).toEqual({ state: "error", error: "x" });
    // 新改动从头再试
    h.autosave.edit(655, "ab", [type(1, 1, "b")]);
    expect(h.autosave.status(655)).toEqual({ state: "pending" });
    await vi.advanceTimersByTimeAsync(400);
    expect(h.send).toHaveBeenCalledTimes(3);
    // 前面没写上的改动原样留着，接在新改动前面
    expect(h.sent[2].changes).toEqual([type(0, 0, "a"), type(1, 1, "b")]);
    h.gates[2].resolve();
    await vi.advanceTimersByTimeAsync(0);
    expect(h.autosave.status(655)).toEqual({ state: "saved" });
  });

  it("flush 返回 false 表示没写上", async () => {
    const h = harness({ retryDelaysMs: [] });
    h.autosave.edit(655, "a");
    const done = h.autosave.flush(655);
    h.gates[0].reject(new Error("首行不对"));
    expect(await done).toBe(false);
  });
});

describe("Autosave：在途写盘与新改动", () => {
  it("同一页不并发写：新改动等上一笔写完再送，带上剩余的改动", async () => {
    const h = harness();
    h.autosave.edit(655, "a", [type(0, 0, "a")]);
    const first = h.autosave.flush(655);
    h.autosave.edit(655, "ab", [type(1, 1, "b")]);
    expect(h.autosave.status(655)).toEqual({ state: "saving" });
    expect(h.autosave.flush(655)).toBe(first); // 排在同一笔后面
    h.gates[0].resolve();
    await vi.advanceTimersByTimeAsync(0);
    expect(h.send).toHaveBeenCalledTimes(2);
    expect(h.onSaved).toHaveBeenLastCalledWith(655, "a", "ab");
    expect(h.sent[1]).toMatchObject({ content: "ab", changes: [type(1, 1, "b")] });
    h.gates[1].resolve();
    expect(await first).toBe(true);
    expect(h.onSaved).toHaveBeenLastCalledWith(655, "ab", null);
    expect(h.autosave.status(655)).toEqual({ state: "saved" });
  });

  it("写盘在途时又改又丢：丢不掉的那次照常写完，状态回到已保存", async () => {
    const h = harness();
    h.autosave.edit(655, "a");
    const done = h.autosave.flush(655);
    h.autosave.discard(655);
    expect(h.onDiscard).not.toHaveBeenCalled();
    h.gates[0].resolve();
    expect(await done).toBe(true);
    expect(h.autosave.status(655)).toEqual({ state: "saved" });
  });

  it("写盘在途时来的整篇改写（先确认圈注、紧接着格式化）：轮到它送出时仍带自己的来源，不被上一笔写盘清掉", async () => {
    const h = harness();
    h.autosave.edit(655, "ab", [type(0, 0, "ab")]);
    const done = h.autosave.flush(655);
    h.autosave.edit(655, "AB", [], "format");
    expect(h.sent.map((request) => [request.content, request.reason])).toEqual([["ab", undefined]]);
    h.gates[0].resolve();
    await vi.advanceTimersByTimeAsync(0);
    expect(h.sent[1]).toEqual({ page: 655, content: "AB", changes: [], reason: "format" });
    h.gates[1].resolve();
    expect(await done).toBe(true);
    // 来源随写盘成功清掉：之后的普通改动不带它
    h.autosave.edit(655, "ABC", [type(2, 2, "C")]);
    void h.autosave.flush(655);
    expect(h.sent[2]).toEqual({ page: 655, content: "ABC", changes: [type(2, 2, "C")], reason: undefined });
  });

  it("整篇改写没写上：来源留着，重试时仍带着", async () => {
    const h = harness({ retryDelaysMs: [1000] });
    h.autosave.edit(655, "AB", [], "format");
    void h.autosave.flush(655);
    h.gates[0].reject(new Error("disk full"));
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(1000);
    expect(h.sent.map((request) => request.reason)).toEqual(["format", "format"]);
    h.gates[1].resolve();
    await vi.advanceTimersByTimeAsync(0);
  });
});

describe("Autosave：丢弃", () => {
  it("还没写盘的改动丢掉后不再写盘，缓冲回到磁盘上的内容", async () => {
    const h = harness();
    h.autosave.edit(655, "a");
    h.autosave.discard(655);
    expect(h.onDiscard).toHaveBeenCalledWith(655);
    expect(h.autosave.status(655)).toEqual({ state: "saved" });
    await vi.advanceTimersByTimeAsync(10000);
    expect(h.send).not.toHaveBeenCalled();
    h.autosave.edit(655, "b");
    await vi.advanceTimersByTimeAsync(400);
    expect(h.send).toHaveBeenCalledTimes(1);
  });
});

describe("Autosave：没写盘的缓冲留存", () => {
  it("改动即留存，写盘成功或丢弃后清掉；上次留下的由 unsaved 交出", async () => {
    const { store, data } = memoryStore({ 312: "@312\n上次没写盘的\n" });
    const h = harness({ store });
    expect(h.autosave.unsaved()).toEqual({ 312: "@312\n上次没写盘的\n" });
    expect(h.sent).toEqual([]);
    h.autosave.edit(655, "a", [type(0, 0, "a")]);
    expect(data.get(655)).toBe("a");
    await vi.advanceTimersByTimeAsync(400);
    h.gates[0].resolve();
    await vi.advanceTimersByTimeAsync(0);
    expect(data.has(655)).toBe(false);
    expect(data.get(312)).toBe("@312\n上次没写盘的\n");
    // 恢复：当作一次没有逐处改动的整篇改写，照常自动保存
    h.autosave.edit(312, "@312\n上次没写盘的\n", [], "restore");
    await vi.advanceTimersByTimeAsync(400);
    expect(h.sent[1]).toMatchObject({ page: 312, changes: [], reason: "restore" });
    h.gates[1].resolve();
    await vi.advanceTimersByTimeAsync(0);
    expect(data.size).toBe(0);
    expect(h.autosave.unsaved()).toEqual({ 312: "@312\n上次没写盘的\n" }); // 快照不随之后的保存变
  });

  it("上次留下的缓冲不要了就清掉", () => {
    const { store, data } = memoryStore({ 312: "x", 313: "y" });
    const h = harness({ store });
    h.autosave.forget([312]);
    expect(data.has(312)).toBe(false);
    expect(data.get(313)).toBe("y");
  });

  it("不留存时什么都不存", async () => {
    const h = harness({ store: null });
    expect(h.autosave.unsaved()).toEqual({});
    h.autosave.edit(655, "a");
    await vi.advanceTimersByTimeAsync(400);
    h.gates[0].resolve();
    await vi.advanceTimersByTimeAsync(0);
    expect(h.autosave.status(655)).toEqual({ state: "saved" });
  });
});

describe("Autosave：多页与卸载", () => {
  it("各页独立写盘，flushAll 把所有没写盘的改动立即送出", async () => {
    const h = harness();
    h.autosave.edit(312, "a");
    h.autosave.edit(313, "b");
    h.autosave.flushAll();
    expect(h.sent.map((r) => r.page)).toEqual([312, 313]);
    h.gates.forEach((gate) => gate.resolve());
    await vi.advanceTimersByTimeAsync(0);
    expect([h.autosave.status(312), h.autosave.status(313)]).toEqual([{ state: "saved" }, { state: "saved" }]);
  });

  it("卸载后不再通知，也不再重试", async () => {
    const h = harness({ retryDelaysMs: [1000] });
    const listener = vi.fn();
    h.autosave.subscribe(listener)(); // 退订的不再收到
    const notify = vi.fn();
    h.autosave.subscribe(notify);
    h.autosave.edit(312, "a");
    expect(notify).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(400);
    expect(notify).toHaveBeenCalledTimes(2); // 挂起 → 写盘中
    h.autosave.dispose();
    h.gates[0].reject(new Error("x"));
    await vi.advanceTimersByTimeAsync(5000);
    expect(notify).toHaveBeenCalledTimes(2);
    expect(listener).not.toHaveBeenCalled();
    expect(h.send).toHaveBeenCalledTimes(1);
  });

  it("卸载后又挂回（React 严格模式先清一遍再重跑 effect）：写盘失败照常报错并重试", async () => {
    const h = harness({ retryDelaysMs: [1000] });
    h.autosave.dispose();
    h.autosave.activate();
    h.autosave.edit(312, "a");
    await vi.advanceTimersByTimeAsync(400);
    h.gates[0].reject(new Error("内容首行应为 @312"));
    await vi.advanceTimersByTimeAsync(0);
    expect(h.autosave.status(312)).toEqual({ state: "error", error: "内容首行应为 @312" });
    await vi.advanceTimersByTimeAsync(1000);
    expect(h.send).toHaveBeenCalledTimes(2);
    h.gates[1].resolve();
    await vi.advanceTimersByTimeAsync(0);
    expect(h.autosave.status(312)).toEqual({ state: "saved" });
  });
});

describe("createDraftStore", () => {
  it("存储可用时留在存储里，别的键不碰", () => {
    const data = new Map<string, string>([["other-setting", "on"]]);
    const storage = {
      get length() { return data.size; },
      key: (i: number) => [...data.keys()][i] ?? null,
      getItem: (k: string) => data.get(k) ?? null,
      setItem: (k: string, v: string) => { data.set(k, v); },
      removeItem: (k: string) => { data.delete(k); },
    } as unknown as Storage;
    const store = createDraftStore(storage);
    expect(store.load()).toEqual({});
    store.save(655, "a");
    store.save(656, "b");
    expect(createDraftStore(storage).load()).toEqual({ 655: "a", 656: "b" });
    store.clear(655);
    expect(store.load()).toEqual({ 656: "b" });
    expect(data.get("other-setting")).toBe("on");
  });

  it("存储写不进去或读不了时，缓冲还在内存里", () => {
    const storage = {
      get length() { throw new Error("SecurityError"); },
      key: () => null,
      getItem: () => { throw new Error("SecurityError"); },
      setItem: () => { throw new Error("QuotaExceededError"); },
      removeItem: () => { throw new Error("SecurityError"); },
    } as unknown as Storage;
    const store = createDraftStore(storage);
    store.save(655, "a");
    expect(store.load()).toEqual({ 655: "a" });
    store.clear(655);
    expect(store.load()).toEqual({});
    expect(createDraftStore(null).load()).toEqual({});
  });
});
