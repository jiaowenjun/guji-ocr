import { callPageTool } from "@/lib/page-tool";
// 数据集对照视图：扫描原图 | 刻本渲染 | .gj 编辑器 三列对照
// 清单经本地 API 读取 manifest；scripts/link-dataset.sh 只准备资源符号链接；
// 改动自动保存：datasetSave dev 中间件（scripts/dataset-save-plugin.ts）写回
// datasets/kangxi-gold/annotations/NNNN.gj，逐处改动记入 datasets/kangxi-gold/edit-history/NNNN.jsonl。
// 渲染列宽度跟随原图列显示宽：unit = (显示宽 − 2px) / 横向字格数（pageColumns）。
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { createPortal } from "react-dom";
import { ChevronLeft, ChevronRight, Database, ListFilter, Plus, ScanText } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Separator } from "@/components/ui/separator";
import { formatDocument } from "@/components/dataset/format-document";
import { overflowNote, truncateOverflow } from "@/components/dataset/format-overflow";
import { HeadwordStrip } from "@/components/dataset/HeadwordStrip";
import { resolvePageContinuation } from "@/components/dataset/headwords";
import { FlowTiming } from "@/lib/flow-timing";
import { DatasetWorkspace } from "./DatasetWorkspace";
import { useToolbarSlot } from "@/hooks/use-toolbar-slot";
import type { DatasetConfig } from "@/datasets/config";
import { resolveDatasetIndexConfig } from "@/datasets/kangxi";
import { Autosave, type SaveRequest } from "@/components/dataset/autosave";
import type { DocChange } from "@/components/editor/changes";
import { previewConfirmChanges, previewConfirmNotes, type ConfirmedPreviews } from "./preview-confirm";

export interface PageEntry {
  page: number;
  image: string;
  gj: string;
  width: number;
  height: number;
  status?: "draft" | "first" | "final"; // 草稿 / 初校 / 精校（存于 manifest.json）
}

/** 页标签：内部值 ↔ 中文名与展示色 */
const STATUS_META: Record<PageEntry["status"] & string, { label: string; dot: string; text: string }> = {
  draft: { label: "草稿", dot: "bg-muted-foreground", text: "text-muted-foreground" },
  first: { label: "初校", dot: "bg-amber-500", text: "text-amber-600" },
  final: { label: "精校", dot: "bg-emerald-500", text: "text-emerald-600" },
};

const stem = (page: number) => String(page).padStart(4, "0");

/** 编辑器里改缓冲的次数，按自动保存的实例记。格式化的几步各写各的盘，一步写盘期间用户又打了字的话，手里的全文
 *  已经过时：前后各读一次这个，不一样就停。flush 要等缓冲全部写完才返回，查自动保存的缓冲查不出来 */
const bufferEdits = new WeakMap<Autosave, number>();
const noteEdit = (autosave: Autosave) => bufferEdits.set(autosave, (bufferEdits.get(autosave) ?? 0) + 1);
const editsSince = (autosave: Autosave) => bufferEdits.get(autosave) ?? 0;

/** 写盘；没写上就抛错，信息给用户看。keepalive：离开页面前发出的那一次不被取消。
 *  正文写回而草稿变动历史没记上时提个醒，不算保存失败 */
async function postSave(request: SaveRequest): Promise<void> {
  const res = await fetch("/dataset/save", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(request),
    keepalive: true,
  });
  const data = (await res.json().catch(() => ({}))) as { ok?: boolean; error?: string; historyError?: string };
  if (!res.ok || !data.ok) throw new Error(data.error ?? `HTTP ${res.status}`);
  if (data.historyError) {
    toast.warning(`@${request.page} 已保存，但草稿变动历史没记上：${data.historyError}`, { duration: Infinity });
  }
}

/** 当前 manifest 页清单及配置（只读 API） */
function useDatasetIndex() {
  const [config, setConfig] = useState<DatasetConfig | null>(null);
  const [index, setIndex] = useState<PageEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  useEffect(() => {
    let alive = true;
    callPageTool<{ source?: string; config?: unknown; pages: PageEntry[] }>({ action: "dataset-index" })
      .then((data: { source?: string; config?: unknown; pages: PageEntry[] }) => {
        const selected = resolveDatasetIndexConfig(data.config, data.source);
        if (alive) {
          setConfig(selected);
          setIndex(data.pages);
          setError(null);
        }
      })
      .catch((e: unknown) =>
        alive && setError(e instanceof Error ? e.message : String(e)),
      );
    return () => {
      alive = false;
    };
  }, [reloadKey]);
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);
  /** 不重读清单，直接用一次请求捎带回来的（加页的响应里有） */
  const apply = useCallback((data: { source?: string; config?: unknown; pages: PageEntry[] }) => {
    setConfig(resolveDatasetIndexConfig(data.config, data.source));
    setIndex(data.pages);
    setError(null);
  }, []);
  return { index, config, error, reload, apply };
}

/** 各页 .gj 原文缓存；ensure() 缺失即取（含预取），失败页可重试 */
function useDatasetText() {
  const [texts, setTexts] = useState<Record<number, string>>({});
  const textsRef = useRef(texts);
  const pending = useRef(new Set<number>());
  const ensure = useCallback((pages: number[]) => {
    for (const page of pages) {
      if (page in textsRef.current || pending.current.has(page)) continue;
      pending.current.add(page);
      fetch(`/dataset/annotations/${stem(page)}.gj`)
        .then((r) => (r.ok ? r.text() : Promise.reject(new Error(String(r.status)))))
        .then((text) => {
          textsRef.current[page] = text;
          setTexts({ ...textsRef.current });
        })
        .catch(() => {
          pending.current.delete(page);
        });
    }
  }, []);
  const put = useCallback((page: number, text: string) => {
    textsRef.current[page] = text;
    setTexts({ ...textsRef.current });
  }, []);
  return { texts, ensure, put };
}

export function DatasetView({
  editorTheme = "light",
}: {
  editorTheme?: "light" | "dark";
}) {
  const { index, config, error, reload, apply } = useDatasetIndex();
  const [idx, setIdx] = useState(0);
  // 页清单状态筛选（默认全显；只作用于清单列表，翻页仍在全集循环）
  const [statusFilter, setStatusFilter] = useState<Set<NonNullable<PageEntry["status"]>>>(
    () => new Set(Object.keys(STATUS_META) as NonNullable<PageEntry["status"]>[]),
  );
  const statusCounts = useMemo(() => {
    const c: Record<NonNullable<PageEntry["status"]>, number> = { draft: 0, first: 0, final: 0 };
    for (const p of index ?? []) c[p.status ?? "first"]++;
    return c;
  }, [index]);
  const visiblePages = useMemo(
    () => (index ?? []).map((p, i) => ({ p, i })).filter(({ p }) => statusFilter.has(p.status ?? "first")),
    [index, statusFilter],
  );
  const [edits, setEdits] = useState<Record<number, string>>({});
  const { texts, ensure, put } = useDatasetText();
  // 自动保存（取代「保存」按钮）：编辑缓冲一变就写盘，逐处改动随请求记入草稿变动历史
  const [autosave] = useState(() => new Autosave({
    send: postSave,
    onBuffer: (at, content) => setEdits((prev) => ({ ...prev, [at]: content })),
    onSaved: (at, content, buffer) => {
      put(at, content); // 立即可见，避免再等 fetch
      setEdits((prev) => {
        if (!(at in prev)) return prev;
        if (buffer === null) {
          const { [at]: _drop, ...rest } = prev;
          return rest;
        }
        return { ...prev, [at]: buffer };
      });
    },
    onDiscard: (at) => setEdits(({ [at]: _drop, ...rest }) => rest),
  }));
  const [cells, setCells] = useState(false); // 字格开关：渲染图与原图的格线同开同关（默认关）；空格高亮常开
  const [ocrView, setOcrView] = useState<string | null>(null); // OCR 结果弹窗内容
  // 添加新页进行中；「格式化并初校」从格式化那一步起就置上（见 formatAndAdvance）：这期间加页、改标签、格式化的入口都停用
  const [addBusy, setAddBusy] = useState(false);
  const [jumpTo, setJumpTo] = useState<number | null>(null); // 添加成功后跳转
  // 进行中的加页计时（FlowTiming）：加页响应回来后，等清单刷新、新页文本取到再收尾
  const flow = useRef<FlowTiming | null>(null);
  const toolbarSlot = useToolbarSlot(); // 工具栏注入壳层插槽（见 JSX 内 portal）

  // 清单刷新后跳到新添加的页
  useEffect(() => {
    if (index && jumpTo !== null) {
      const i = index.findIndex((p) => p.page === jumpTo);
      if (i >= 0) {
        setIdx(i);
        setJumpTo(null);
      }
    }
  }, [index, jumpTo]);

  const entry = index?.[idx];
  const page = entry?.page;
  const original = page !== undefined ? texts[page] : undefined;

  // 加页各步的前端耗时：清单里出现新页记一步，新页文本取到再记一步并送出（写 logs/add-timing.jsonl）
  useEffect(() => {
    const running = flow.current;
    if (!running) return;
    if (!running.has("index") && index?.some((p) => p.page === running.page)) running.lap("index");
    if (running.has("index") && running.page in texts) {
      running.lap("text");
      flow.current = null;
      running.send();
    }
  }, [index, texts]);
  const text = page !== undefined ? (edits[page] ?? original) : undefined;
  const dirty = page !== undefined && edits[page] !== undefined && edits[page] !== original;

  // 当前页 + 相邻页预取
  useEffect(() => {
    if (!index) return;
    ensure([index[idx]?.page, index[idx - 1]?.page, index[idx + 1]?.page].filter(
      (p): p is number => p !== undefined,
    ));
  }, [index, idx, ensure]);

  // 页首跨页归属：当前页用编辑缓冲实时判定；回溯读已取文本（含各页未保存编辑）
  const indexPages = useMemo(() => (index ? index.map((p) => p.page) : []), [index]);
  const knownTexts = useMemo(() => ({ ...texts, ...edits }), [texts, edits]);
  const continuation = useMemo(
    () => (page !== undefined ? resolvePageContinuation(text, page, indexPages, knownTexts) : null),
    [text, page, indexPages, knownTexts],
  );
  // 宿主候选页缺文本：补取后重算（挂起而非跳过，防选错宿主）
  useEffect(() => {
    if (continuation?.state === "pending") ensure(continuation.needPages);
  }, [continuation, ensure]);

  // ←/→、Ctrl-N/P 翻页，循环（编辑器/表单聚焦时不劫持——Ctrl-N/P 是 CodeMirror 行移动）
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!index || (e.target as HTMLElement | null)?.closest(".cm-editor, input, textarea, select")) return;
      const np = (e.ctrlKey || e.metaKey) && !e.altKey ? e.key.toLowerCase() : null;
      if (np === "n" || np === "p") e.preventDefault(); // Ctrl-P 别落进浏览器打印
      if (e.key === "ArrowRight" || np === "n") {
        setIdx((idx + 1) % index.length);
      } else if (e.key === "ArrowLeft" || np === "p") {
        setIdx((idx - 1 + index.length) % index.length);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, idx]);

  const onChange = useCallback(
    (value: string) => {
      if (page === undefined) return;
      autosave.edit(page, value);
      noteEdit(autosave);
    },
    [autosave, page],
  );
  const onDocChange = useCallback(
    (changes: readonly DocChange[]) => {
      if (page !== undefined) autosave.addChanges(page, changes);
    },
    [autosave, page],
  );

  /** 丢弃还没写盘的改动，缓冲回到磁盘上的内容 */
  const reset = () => {
    if (page !== undefined) {
      autosave.discard(page);
      noteEdit(autosave);
    }
  };

  // 直接添加的下一页：清单最大页 +1，封顶 7738，无需二次确认（「添加新页」与「格式化并初校」共用）
  const nextPage = Math.min(7738, (index?.[index.length - 1]?.page ?? 312) + 1);

  /** 添加新页：桥接 kangxi_page_tool.py（sqlite 优先，缺则增量爬取），完成后跳到新页。
   *  响应带回最新清单（index），不必再读一遍；响应里没有就照旧重读。
   *  setStatus：「格式化并初校」把「本页标签改为初校」并进这一次请求——后端先改标签并落盘，成了再加页。
   *  新页页首接着上一页末字头的余文，取的是盘上的上一页 .gj：上一页有没写盘的改动，先写盘再添加 */
  const addPage = async (n: number, setStatus?: { page: number; to: NonNullable<PageEntry["status"]> }) => {
    if (!Number.isInteger(n) || n < 1 || n > 7738) {
      toast.error(`页码应为 1-7738 的整数（当前：${n}）`, { duration: Infinity });
      return;
    }
    setAddBusy(true);
    const notification = toast.loading(`正在添加 @${n}…`);
    // 「格式化并初校」已为这一页开了计时就接着用，否则从点击起算
    const timing = flow.current?.page === n ? flow.current : new FlowTiming(n, "add");
    flow.current = timing;
    try {
      const data = await callPageTool<{
        counts?: { chars: number; unencoded: number; with_text: number };
        summaries?: string[];
        index?: { source?: string; config?: unknown; pages: PageEntry[] };
      }>({ action: "add", page: n, ...(setStatus ? { setStatus } : {}) });
      timing.lap("add"); // 点击到响应返回：网络往返＋Python 进程全程（并进来的改标签也在里面）
      const { counts, summaries } = data;
      if (data.index) apply(data.index);
      else reload();
      setJumpTo(n);
      toast.success(`已添加 @${n}`, {
        id: notification,
        description: `字头 ${counts?.chars ?? "?"} 个，含释义 ${counts?.with_text ?? "?"}，未编码 ${counts?.unencoded ?? 0}${summaries?.length ? "；" + summaries.join("；") : ""}${
          setStatus ? `；@${setStatus.page} 标签已改为「${STATUS_META[setStatus.to].label}」` : ""
        }`,
      });
    } catch (e) {
      toast.error(`添加 @${n} 失败`, {
        id: notification,
        description: e instanceof Error ? e.message : String(e),
        duration: Infinity,
      });
      // 捎带的改标签可能已经落盘、只是加页那一段没成：重读清单，标签按钮照实显示
      if (setStatus) reload();
      timing.lap("add"); // 失败等了多久同样要记
      flow.current = null;
      timing.send(false);
    } finally {
      setAddBusy(false);
    }
  };

  /** 改页标签（只写 manifest），成功后重新查询清单。成了才返回 true */
  const setStatusOf = async (to: NonNullable<PageEntry["status"]>): Promise<boolean> => {
    if (page === undefined) return false;
    try {
      await callPageTool({ action: "status", page, status: to });
      reload();
      toast.success(`@${page} 标签已改为「${STATUS_META[to].label}」`);
      return true;
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e), { duration: Infinity });
      return false;
    }
  };

  // ⌘S/Ctrl+S 立即保存（平时不必按）：编辑器聚焦时也生效（区别于 ←/→ 翻页），并拦截浏览器“存储页面”默认行为
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.altKey || e.key.toLowerCase() !== "s") return;
      e.preventDefault();
      if (dirty) void autosave.flush(page);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [autosave, page, dirty]);

  const saveStatus = useSyncExternalStore(autosave.subscribe, () => autosave.status(page ?? -1));
  // 写盘失败：同一页只留一条通知，写上后收起
  useEffect(() => {
    if (saveStatus.state !== "error") return;
    toast.error(`@${page} 没保存上：${saveStatus.error}`, {
      id: `autosave:${page}`,
      description: "改动还在编辑器里，稍后自动重试；也可按 ⌘S 立即重试，或点「重置」丢弃。",
      duration: Infinity,
    });
    return () => {
      toast.dismiss(`autosave:${page}`);
    };
  }, [page, saveStatus]);

  // 切走标签页、离开页面前，把还没写盘的改动立即送出；卸载后不再重试
  useEffect(() => {
    // 严格模式下这个 effect 先清一遍再重跑：清的时候卸载过，挂回时必须恢复
    autosave.activate();
    const flush = () => autosave.flushAll();
    const onHide = () => {
      if (document.visibilityState === "hidden") flush();
    };
    window.addEventListener("pagehide", flush);
    document.addEventListener("visibilitychange", onHide);
    return () => {
      window.removeEventListener("pagehide", flush);
      document.removeEventListener("visibilitychange", onHide);
      flush();
      autosave.dispose();
    };
  }, [autosave]);

  // 上次离开页面前没写盘的改动留在 localStorage：交给用户定夺，恢复即自动保存
  const [unsaved, setUnsaved] = useState(() => autosave.unsaved());
  useEffect(() => {
    const pages = Object.keys(unsaved);
    if (pages.length === 0) return;
    toast(`有 ${pages.length} 页改动没保存上`, {
      id: "unsaved-drafts",
      description: `@${pages.join("、@")}（上次离开页面时没写盘）。恢复后立即自动保存，会覆盖这些页现在的文件内容。`,
      duration: Infinity,
      action: {
        label: "恢复",
        onClick: () => {
          for (const [at, content] of Object.entries(unsaved)) autosave.edit(Number(at), content, [], "restore");
          setUnsaved({});
        },
      },
      cancel: {
        label: "丢弃",
        onClick: () => {
          autosave.forget(Object.keys(unsaved).map(Number));
          setUnsaved({});
        },
      },
    });
    return () => {
      toast.dismiss("unsaved-drafts");
    };
  }, [autosave, unsaved]);

  /** 格式化（一键）：<U+xxxx>编号转写为实际字符、全角及行首半角空格逐个→*、行内半角空格串→*、正文后尾空白清除、
   *  ◎→〇、•・→·、〔书名〕→【书名】、全角括号/速记归一、#(X 补右括号、同行重复 # 合并、行首逗号回贴前行大字、自动流式＋均式折行，
   *  保留大小字边界与显式 $ 换列。
   *  格式化即保存（2026-11-15）：不等防抖立刻写盘，缓冲与磁盘同形；没写上时改动留在缓冲里等重试。
   *  页上还有预览（未录的圈注、缺的 *）时先把它们都补上（confirmed 由校对区算好：补上之后的文本与逐处改动）：这是
   *  单独的一次写盘，逐处记入草稿变动历史；格式化在补上之后的文本上做，另一次写盘。
   *  格式化之后正文排到第 9 大列及以后的部分不在这一页上，截去（format-overflow.ts）：又是单独的一步，历史里记
   *  input.format-truncate。已是标准写法、只是页尾溢出的，截断照做。
   *  几步各写各的盘，后一步等前一步写完再排。返回写盘是否成功（缓冲已全部写盘）：没写上时改动留在缓冲里等重试，通知见上；
   *  写盘期间用户又打了字，没做完的步骤留给下一次点击，返回 false */
  const formatText = async (confirmed?: ConfirmedPreviews): Promise<boolean> => {
    if (page === undefined || text === undefined) return false;
    /** 几步各写各的盘，后一步等前一步写完再排：后面的改动位置以前一步写盘的文本为准，并作同一次保存的话服务端核对
     *  不上，历史里就只剩整篇改写。写盘失败不拦后面的步骤（都留在缓冲里等自动重试）；写盘期间用户又打了字才停
     *  （bufferEdits 前后不一样）：手里的全文已经过时，不能盖掉新打的字，剩下的留给下一次点击 */
    if (confirmed) {
      autosave.edit(page, confirmed.stars.text, previewConfirmChanges(confirmed));
      const typed = editsSince(autosave);
      const ok = await autosave.flush(page);
      if (ok && editsSince(autosave) !== typed) return false;
    }
    const source = confirmed?.stars.text ?? text;
    const { text: formatted, spaces, circles, dots, brackets, codepoints } = formatDocument(source, config?.layout);
    const cut = truncateOverflow(formatted, config?.layout);
    const reformatted = formatted !== source;
    if (!reformatted && !cut && !confirmed) {
      toast.success(`@${page} 已是标准写法，无需格式化`);
      // 已是标准写法：缓冲里可能还留着没写盘的改动，照样送出
      return autosave.flush(page);
    }
    let saved: Promise<boolean> = Promise.resolve(true);
    if (reformatted) {
      autosave.edit(page, formatted, [], "format");
      const typed = editsSince(autosave);
      saved = autosave.flush(page);
      if (cut) {
        // 截断的改动位置以格式化之后写盘的文本为准：先等全文写完
        const ok = await saved;
        if (ok && editsSince(autosave) !== typed) return false; // 写盘期间用户又打了字：截断留给下一次点击
      }
    }
    if (cut) {
      autosave.edit(page, cut.text, [cut.change]);
      saved = autosave.flush(page);
    }
    const detail = [
      ...(confirmed ? previewConfirmNotes(confirmed) : []),
      codepoints > 0 ? `<U+xxxx>→字符 ${codepoints} 处` : "",
      spaces > 0 ? `占位空格→* ${spaces} 处` : "",
      circles > 0 ? `◎→〇 ${circles} 处` : "",
      dots > 0 ? `•・→· ${dots} 处` : "",
      brackets > 0 ? `〔〕→【】 ${brackets} 处` : "",
      // 只补了预览或只截了页尾、别的本来就是标准写法
      reformatted ? "流式＋均式排版、括号归一、字头独占一行" : "",
      cut ? overflowNote(cut) : "",
    ]
      .filter(Boolean)
      .join("；");
    if (await saved) toast.success(`@${page} 已格式化（${detail}）并保存 ${stem(page)}.gj`);
    return saved;
  };

  /** 「格式化并初校」：收尾的三件事一步做完，前一件成了才做下一件——格式化并写盘 → 标签改为「初校」→ 添加新页。
   *  后两步并进一次加页请求：后端先改标签并落盘，成了再加页。
   *  新页页首接着本页末字头的余文，加页时读的是盘上的本页：写盘没成功就停下，不改标签、不加页。改标签没成功也不加页——
   *  加完就翻到新页去了，这一步没做成没人看见。
   *  从格式化起就置 addBusy：三步里加页、改标签、格式化的入口都不再响应，连点两下不会加出两页 */
  const formatAndAdvance = async (confirmed?: ConfirmedPreviews) => {
    if (addBusy) return;
    setAddBusy(true);
    const timing = new FlowTiming(nextPage, "advance");
    flow.current = timing;
    try {
      if (!(await formatText(confirmed))) {
        flow.current = null; // 没走到加页：这份计时没有对照的 add 记录，不送
        return;
      }
      timing.lap("format");
      if (page === undefined) {
        flow.current = null;
        return;
      }
      await addPage(nextPage, { page, to: "first" });
    } finally {
      setAddBusy(false);
    }
  };

  /** 显示 OCR 结果：弹窗展示该页 OCR markdown */
  const ocrShow = async () => {
    if (page === undefined) return;
    try {
      const data = await callPageTool<{ markdown: string | null; hint?: string }>({ action: "ocr-view", page });
      setOcrView(data.markdown ?? data.hint ?? "（无内容）");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e), { duration: Infinity });
    }
  };

  if (error || !index) {
    return (
      <div className="text-muted-foreground flex flex-1 flex-col items-center justify-center gap-2 p-8 text-sm">
        <Database className="size-10 opacity-30" />
        <p>{error ? "数据集访问层读取失败" : "正在读取数据集清单…"}</p>
        {error ? (
          <p className="text-xs">
            {error}；请确认本地开发服务可用后刷新页面
          </p>
        ) : null}
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* 工具栏经 portal 注入 App 壳层单行工具栏左侧插槽，与其合并为一行 */}
      {toolbarSlot &&
        createPortal(
          <>
        <div className="flex items-center gap-1">
          <Button variant="outline" size="icon-sm" aria-label="上一页" title="上一页（← 或 Ctrl-P）" onClick={() => setIdx((idx - 1 + index.length) % index.length)}>
            <ChevronLeft />
          </Button>
          <Button variant="outline" size="icon-sm" aria-label="下一页" title="下一页（→ 或 Ctrl-N）" onClick={() => setIdx((idx + 1) % index.length)}>
            <ChevronRight />
          </Button>
        </div>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="outline" size="sm">
              {statusFilter.size < Object.keys(STATUS_META).length ? (
                <ListFilter className="size-3.5 text-amber-600" aria-label="状态筛选生效中" />
              ) : null}
              {entry ? `第 ${idx + 1}/${index.length} 页 · @${page}` : "页码"}
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start">
            <DropdownMenuLabel className="flex items-center justify-between gap-3">
              <span>{config?.title ?? "数据集"} 页清单</span>
              <span className="text-xs font-normal text-muted-foreground">
                {visiblePages.length}/{index.length}
              </span>
            </DropdownMenuLabel>
            <div className="flex items-center gap-1 px-1 pb-1">
              {(Object.keys(STATUS_META) as NonNullable<PageEntry["status"]>[]).map((s) => (
                <DropdownMenuCheckboxItem
                  key={s}
                  checked={statusFilter.has(s)}
                  onCheckedChange={(checked) =>
                    setStatusFilter((prev) => {
                      const next = new Set(prev);
                      if (checked) next.add(s);
                      else next.delete(s);
                      return next;
                    })
                  }
                  onSelect={(e) => e.preventDefault()} // 切筛选不关菜单
                  className="gap-1.5 py-1 pr-6 text-xs"
                >
                  <span className={`inline-block size-1.5 shrink-0 rounded-full ${STATUS_META[s].dot}`} />
                  {STATUS_META[s].label}
                  <span className="text-muted-foreground">{statusCounts[s]}</span>
                </DropdownMenuCheckboxItem>
              ))}
            </div>
            <DropdownMenuSeparator />
                  {visiblePages.map(({ p, i }) => (
                    <DropdownMenuItem key={p.page} onClick={() => setIdx(i)}>
                      <span
                        className={`inline-block size-1.5 shrink-0 rounded-full ${STATUS_META[p.status ?? "first"].dot}`}
                      />
                      @{p.page} · {STATUS_META[p.status ?? "first"].label} · {p.image}
                    </DropdownMenuItem>
                  ))}
                  {visiblePages.length === 0 ? (
                    <div className="px-2 py-4 text-center text-xs text-muted-foreground">
                      无匹配页：状态已全部滤除
                    </div>
                  ) : null}
                </DropdownMenuContent>
              </DropdownMenu>

              <DropdownMenu>
                {/* 加页进行中不改标签：两者都是整份重写 manifest.json，同时改会丢掉一方 */}
                <DropdownMenuTrigger asChild>
                  <Button variant="outline" size="sm" disabled={!entry || addBusy}>
                    <span
                      className={`inline-block size-2 rounded-full ${STATUS_META[entry?.status ?? "first"].dot}`}
                    />
                    {STATUS_META[entry?.status ?? "first"].label}
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="start">
                  <DropdownMenuLabel>页标签（存 manifest.json）</DropdownMenuLabel>
                  <DropdownMenuSeparator />
                  {(Object.keys(STATUS_META) as NonNullable<PageEntry["status"]>[]).map((s) => (
                    <DropdownMenuItem key={s} onClick={() => setStatusOf(s)}>
                      <span className={`inline-block size-1.5 rounded-full ${STATUS_META[s].dot}`} />
                      {STATUS_META[s].label}
                      {entry?.status === s ? " ✓" : ""}
                    </DropdownMenuItem>
                  ))}
                </DropdownMenuContent>
              </DropdownMenu>

              <Button
                size="sm"
                variant="outline"
                disabled={addBusy}
                title={`直接添加下一页 @${nextPage}（封顶 7738）`}
                onClick={() => { void addPage(nextPage); }}
              >
                <Plus data-icon="inline-start" />
                {addBusy ? "添加中…" : "添加新页"}
              </Button>


        <Separator orientation="vertical" className="h-5" />

        <Button size="sm" variant="outline" aria-pressed={cells} onClick={() => setCells((v) => !v)}
          title="显示整页字格：渲染图与原图同开同关。空格高亮始终显示，不受此开关影响">
          字格{cells ? "开" : "关"}
        </Button>

        {/* 字头段并入工具栏（原为工具栏下方独立窄条）：多页字头时随 flex-wrap 换行 */}
        <Separator orientation="vertical" className="h-5" />
        <HeadwordStrip page={page} continuation={continuation} />

        <div className="ml-auto flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" disabled={page === undefined} onClick={ocrShow}
            title="弹窗显示该页的 PaddleOCR 识别文本">
            <ScanText data-icon="inline-start" />
            显示OCR结果
          </Button>
        </div>
          </>,
          toolbarSlot,
        )}

      <DatasetWorkspace
        entry={entry}
        config={config}
        text={text}
        originalLoaded={original !== undefined}
        dirty={dirty}
        cells={cells}
        editorTheme={editorTheme}
        onChange={onChange}
        onDocChange={onDocChange}
        saveStatus={saveStatus}
        onReset={reset}
        onFormat={formatText}
        onAdvance={formatAndAdvance}
        busy={addBusy}
        toolbarSlot={toolbarSlot}
      />
          {ocrView !== null ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-6"
          onClick={() => setOcrView(null)}
        >
          <div
            className="bg-background text-foreground max-h-[80vh] w-[560px] max-w-[90vw] overflow-auto rounded-lg border p-4 text-sm shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-2 flex items-center justify-between">
              <span className="font-semibold">PaddleOCR 识别结果 · @{page}</span>
              <Button size="sm" variant="ghost" onClick={() => setOcrView(null)}>关闭</Button>
            </div>
            <pre className="text-muted-foreground whitespace-pre-wrap font-mono text-xs leading-6">
              {ocrView}
            </pre>
          </div>
        </div>
      ) : null}
    </div>
  );
}
