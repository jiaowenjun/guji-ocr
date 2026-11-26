// 校对编辑器的自动保存：缓冲一变就防抖写盘，失败按间隔重试。与 React 无关，状态可订阅。
import type { DocChange } from "@/components/editor/changes";

/** 写盘请求：page 页写成 content；changes 是自上次写盘以来的改动，服务端逐条记入草稿变动历史 */
export interface SaveRequest {
  page: number;
  content: string;
  changes: DocChange[];
  /** 没有逐处改动的整篇改写从哪来 */
  reason?: SaveReason;
}
export type SaveReason = "format" | "restore";

export type SaveState = "saved" | "pending" | "saving" | "error";
export interface SaveStatus {
  state: SaveState;
  /** 写盘失败的原因（服务端给的，或网络错误） */
  error?: string;
}

/** 没写盘的缓冲的留存处。页面意外重载（dev server 重启、误刷新）后由宿主交给用户定夺 */
export interface DraftStore {
  load(): Record<number, string>;
  save(page: number, text: string): void;
  clear(page: number): void;
}

const DRAFT_PREFIX = "guji-draft:";
const NO_DRAFTS: Record<number, string> = {};

function browserStorage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null; // 被禁用或无权访问
  }
}

/** localStorage 实现；写不进去（配额满、隐私模式）的缓冲退到内存里 */
export function createDraftStore(storage: Storage | null = browserStorage()): DraftStore {
  const fallback = new Map<number, string>();
  return {
    load() {
      const drafts: Record<number, string> = {};
      if (storage) {
        try {
          for (let i = 0; i < storage.length; i++) {
            const key = storage.key(i);
            if (!key?.startsWith(DRAFT_PREFIX)) continue;
            const text = storage.getItem(key);
            const page = Number(key.slice(DRAFT_PREFIX.length));
            if (text !== null && Number.isInteger(page)) drafts[page] = text;
          }
        } catch {
          /* 读不了就只剩内存里的 */
        }
      }
      for (const [page, text] of fallback) drafts[page] = text;
      return drafts;
    },
    save(page, text) {
      fallback.set(page, text);
      if (!storage) return;
      try {
        storage.setItem(DRAFT_PREFIX + page, text);
        fallback.delete(page);
      } catch {
        /* 留在内存里 */
      }
    },
    clear(page) {
      fallback.delete(page);
      if (!storage) return;
      try {
        storage.removeItem(DRAFT_PREFIX + page);
      } catch {
        /* 清不掉也不影响自动保存 */
      }
    },
  };
}

export interface AutosaveOptions {
  /** 写盘；没写上就抛错，错误信息给用户看 */
  send: (request: SaveRequest) => Promise<void>;
  /** 缓冲有了没写盘的改动（content 是最新缓冲） */
  onBuffer: (page: number, content: string) => void;
  /** 写盘成功。buffer 是此刻仍没写盘的更新改动，null 表示缓冲与磁盘一致 */
  onSaved: (page: number, content: string, buffer: string | null) => void;
  /** 没写盘的改动被丢弃，缓冲回到磁盘上的内容 */
  onDiscard: (page: number) => void;
  /** 停止输入多久后写盘 */
  delayMs?: number;
  /** 写盘失败后的重试间隔，用完就等下一次改动或手动保存 */
  retryDelaysMs?: number[];
  /** 没写盘缓冲的留存处；null 不留 */
  draftStore?: DraftStore | null;
}

interface PageSave {
  /** 最新缓冲；null 表示与磁盘一致 */
  buffer: string | null;
  /** 还没写盘的改动，按发生顺序 */
  changes: DocChange[];
  /** 还没写盘的改动里整篇改写的来源。写盘成功才随它一起清掉：送出期间又来的一次带着自己的来源，留给下一次送出 */
  reason: { value: SaveReason } | undefined;
  status: SaveStatus;
  timer: ReturnType<typeof setTimeout> | undefined;
  /** 已重试的次数 */
  retries: number;
  /** 在途的写盘；期间的新改动由它接着送出，同一页不会并发写 */
  flight: Promise<boolean> | null;
}

const SAVED: SaveStatus = Object.freeze({ state: "saved" }) as SaveStatus;
const DEFAULT_RETRY_DELAYS = [1000, 2000, 4000, 8000, 16000, 30000];

export class Autosave {
  private readonly send: AutosaveOptions["send"];
  private readonly onBuffer: AutosaveOptions["onBuffer"];
  private readonly onSaved: AutosaveOptions["onSaved"];
  private readonly onDiscard: AutosaveOptions["onDiscard"];
  private readonly delayMs: number;
  private readonly retryDelays: number[];
  private readonly drafts: DraftStore | null;
  private readonly pages = new Map<number, PageSave>();
  private readonly listeners = new Set<() => void>();
  private readonly inherited: Record<number, string>;
  private disposed = false;

  constructor(options: AutosaveOptions) {
    this.send = options.send;
    this.onBuffer = options.onBuffer;
    this.onSaved = options.onSaved;
    this.onDiscard = options.onDiscard;
    this.delayMs = options.delayMs ?? 400;
    this.retryDelays = options.retryDelaysMs ?? DEFAULT_RETRY_DELAYS;
    this.drafts = options.draftStore === undefined ? createDraftStore() : options.draftStore;
    this.inherited = this.drafts?.load() ?? NO_DRAFTS;
  }

  /** 留存处里上次留下的没写盘缓冲（页码 → 文本），本实例接手之前存的 */
  unsaved(): Readonly<Record<number, string>> {
    return this.inherited;
  }

  /** 上次留下的缓冲不要了 */
  forget(pages: readonly number[]): void {
    for (const page of pages) this.drafts?.clear(page);
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  status(page: number): SaveStatus {
    return this.pages.get(page)?.status ?? SAVED;
  }

  /** 缓冲变了：记下改动，停止输入后写盘 */
  edit(page: number, content: string, changes: readonly DocChange[] = [], reason?: SaveReason): void {
    const p = this.stateOf(page);
    if (p.buffer === content) return;
    p.buffer = content;
    if (changes.length) p.changes.push(...changes);
    if (reason) p.reason = { value: reason };
    p.retries = 0;
    this.drafts?.save(page, content);
    this.onBuffer(page, content);
    this.setStatus(p, p.flight ? "saving" : "pending");
    this.cancelTimer(p);
    p.timer = setTimeout(() => {
      p.timer = undefined;
      void this.flush(page);
    }, this.delayMs);
  }

  /** 改动的逐处细节，补记到该页还没写盘的改动上 */
  addChanges(page: number, changes: readonly DocChange[]): void {
    const p = this.stateOf(page);
    if (p.buffer !== null && changes.length) p.changes.push(...changes);
  }

  /** 立即写盘；在途的写盘会接着送出新改动。返回是否已没有没写盘的改动 */
  flush(page: number): Promise<boolean> {
    const p = this.stateOf(page);
    this.cancelTimer(p);
    if (!p.flight) {
      p.flight = this.run(page, p).finally(() => {
        p.flight = null;
      });
    }
    return p.flight;
  }

  /** 所有页没写盘的改动立即送出（切走标签页、页面卸载前） */
  flushAll(): void {
    for (const page of this.pages.keys()) void this.flush(page);
  }

  /** 丢掉没写盘的改动，缓冲回到磁盘上的内容。写盘在途时不动，由宿主禁用入口 */
  discard(page: number): void {
    const p = this.stateOf(page);
    if (p.flight) return;
    this.cancelTimer(p);
    if (p.buffer === null) return;
    p.buffer = null;
    p.changes = [];
    p.reason = undefined;
    p.retries = 0;
    this.drafts?.clear(page);
    this.onDiscard(page);
    this.setStatus(p, "saved");
  }

  /** 宿主挂上：恢复报错与重试（React 严格模式下 effect 先清一遍再重跑，卸载过的实例会原样挂回） */
  activate(): void {
    this.disposed = false;
  }

  /** 卸载：停掉计时，此后写盘失败不再报错、不再重试。在途的写盘照常完成 */
  dispose(): void {
    this.disposed = true;
    for (const p of this.pages.values()) this.cancelTimer(p);
  }

  private stateOf(page: number): PageSave {
    let p = this.pages.get(page);
    if (!p) {
      p = { buffer: null, changes: [], reason: undefined, status: SAVED, timer: undefined, retries: 0, flight: null };
      this.pages.set(page, p);
    }
    return p;
  }

  private cancelTimer(p: PageSave): void {
    if (p.timer === undefined) return;
    clearTimeout(p.timer);
    p.timer = undefined;
  }

  private setStatus(p: PageSave, state: SaveState, error?: string): void {
    if (p.status.state === state && p.status.error === error) return;
    p.status = error === undefined ? { state } : { state, error };
    for (const listener of this.listeners) listener();
  }

  /** 写到没有没写盘的改动为止；送出期间来的新改动接着送 */
  private async run(page: number, p: PageSave): Promise<boolean> {
    while (p.buffer !== null) {
      const content = p.buffer;
      // 送出的改动抄一份：在途期间新来的会追加到 p.changes 上
      const count = p.changes.length;
      const changes = [...p.changes];
      const reason = p.reason;
      this.setStatus(p, "saving");
      try {
        await this.send({ page, content, changes, reason: reason?.value });
      } catch (e) {
        if (p.buffer !== null && !this.disposed) {
          this.setStatus(p, "error", e instanceof Error ? e.message : String(e));
          // 改动原样留着，隔一会儿再试
          if (p.retries < this.retryDelays.length) {
            const delay = this.retryDelays[p.retries];
            p.retries += 1;
            p.timer = setTimeout(() => {
              p.timer = undefined;
              if (!p.flight) void this.flush(page);
            }, delay);
          }
        }
        return false;
      }
      p.retries = 0;
      // 来源随这次送出用掉了（送出期间没换过新的）
      if (p.reason === reason) p.reason = undefined;
      // 送出的改动已经记入历史；期间新来的还留在 changes 里
      p.changes = p.changes.slice(count);
      if (p.buffer === content) {
        p.buffer = null;
        this.drafts?.clear(page);
      }
      this.onSaved(page, content, p.buffer);
      if (p.buffer === null) {
        this.setStatus(p, "saved");
        return true;
      }
    }
    return true;
  }
}
