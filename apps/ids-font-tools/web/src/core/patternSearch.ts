/**
 * 按部件反查：IDS 模式（含通配符）→ 候选字列表。
 *
 * 模式语法 = IDS 序列 + 通配符叶（x / X / *，拉丁字母不会出现在 IDS 部件中，无歧义）。
 * 如 ⿰x几 = 左右结构且右部件为「几」→ 机 叽 肌 饥 凯 …
 *
 * 匹配只看「哪些部件、什么相对位置」，不拘泥于描述的写法（实测案例 ⿳⺊日x）：
 *   同轴扁平  ⿳⺊日韭 与 ⿱⿱⺊日韭、⿲氵𠦝亍 与 ⿰氵⿰𠦝亍 是同一结构——
 *             同向的连续运算符拍平成一条部件序列（上下 ⿱⿳ → v，左右 ⿰⿲ → h）
 *   通配符    吞同轴上连续 ≥1 个部件：⿳⺊日x 命中 ⿱⿳⺊日八土（x = 八、土）
 *   折叠/展开 部件与其兜底拆解式互认：⿳⺊日𡉀 ≡ ⿳⺊日⿱八土（需传入兜底映射）
 * 包围类 ⿴–⿺ 与叠加 ⿻ 保持二元，不拍平。
 *
 * 数据源：ids-unicode-index.json 全量键（CHISE + cjkvi 反查口径）。
 * 全量 110k+ 键一次性预解析（浏览器约 150ms，分块调度避免卡顿），
 * 之后每次全扫描匹配仅 ~10ms，可随输入实时搜索。
 * 源数据中无法解析的键（无运算符的裸序列、⿼⿽ 等新增 IDC）如实跳过并计数。
 */
import { parse, children, type IDS, type Character, type HTMLCode } from './parse'
import type { UnicodeIndex } from './unicodeIndex'

const WILDCARDS = new Set(['x', 'X', '*'])

/** 命中：一个码位一条（同一码位多条 IDS 描述去重合并） */
export interface PatternHit {
  cp: string
  inFont: boolean
  /** 首选 IDS 描述（点击载入工坊用） */
  ids: string
  /** 该码位所有命中描述（tooltip 展示） */
  idsAll: string[]
  /** 总笔画（Unihan kTotalStrokes，简体字形）；null = 无记录（私用区等），排在末尾 */
  strokes: number | null
}

/** 扁平化后的叶（原样保留 parse.ts 的 char / html 节点） */
type FlatLeaf = Character | HTMLCode
/** 扁平化节点：组 = 轴（'v' 上下 | 'h' 左右 | 其余运算符）+ 同轴上提后的子序列 */
export interface FlatNode {
  type: string
  kids: FlatItem[]
}
type FlatItem = FlatLeaf | FlatNode

export interface PreparedSearchIndex {
  entries: { ids: string; ast: IDS; flat: FlatItem; cands: [string, number][] }[]
  /** 无法解析而跳过的源键数 */
  skipped: number
  /** 高频字码位 → 频序（glyphs-frequent.txt，行序即频序） */
  freqRank: Map<string, number>
  /** 码位 → 总笔画（索引 strokes；旧版索引为空表） */
  strokes: Map<string, number>
  /** 叶码位 → 拆解式的缓存，按兜底映射对象区分（同一映射重复搜索只解析一次） */
  expandMemo: WeakMap<Record<string, string>, Map<number, FlatNode | null>>
}

/** 模式即普通 IDS 解析（x / * 自然解析为 char 叶再按通配符解读）；宽容去除空白 */
export function parsePattern(pattern: string): IDS | null {
  return parse(pattern.replace(/\s+/g, ''))
}

const isLeaf = (n: FlatItem): n is FlatLeaf => n.type === 'char' || n.type === 'html'
const isWildcard = (n: FlatItem): boolean => n.type === 'char' && WILDCARDS.has((n as Character).char)

/** 模式中是否含通配符（无通配符 = 精确结构匹配，无命中时的引导提示要用） */
export function containsWildcard(ids: IDS): boolean {
  if (ids.type === 'char' && WILDCARDS.has((ids as Character).char)) return true
  return children(ids).some(containsWildcard)
}

const AXIS: Record<string, string> = { '⿱': 'v', '⿳': 'v', '⿰': 'h', '⿲': 'h' }

/** 同轴扁平化：⿱⿳AB CD / ⿳A⿱BC → 同一条 v 序列；叶原样 */
export function flattenIds(n: IDS): FlatItem {
  if (n.type === 'char' || n.type === 'html') return n as FlatLeaf
  const axis = AXIS[n.type] ?? n.type
  const spliced = axis === 'v' || axis === 'h'
  const kids: FlatItem[] = []
  for (const c of children(n)) {
    const f = flattenIds(c)
    if (spliced && !isLeaf(f) && f.type === axis) kids.push(...f.kids)
    else kids.push(f)
  }
  return { type: axis, kids }
}

/* ---------------- 匹配 ---------------- */

interface MatchCtx {
  /** 兜底映射（码位 hex → 拆解式）；缺省则部件不与其拆解式互认 */
  fallback: Record<string, string> | null
  /** 叶的码位 → 其拆解式（扁平化后）；null = 无可用拆解。数值键：全扫描逐条目要查，省去字符串化 */
  expandMemo: Map<number, FlatNode | null>
}

/** 拆解式可层层下钻，设深度上限防数据成环时无限递归 */
const MAX_EXPAND_DEPTH = 16

/** 叶的兜底拆解式（扁平化）；通配符、实体叶、组节点、无拆解者均为 null */
function expandOf(n: FlatItem, ctx: MatchCtx): FlatNode | null {
  if (!isLeaf(n) || isWildcard(n) || n.type !== 'char') return null
  const cp = n.char.codePointAt(0)!
  let hit = ctx.expandMemo.get(cp)
  if (hit === undefined) {
    const ids = ctx.fallback?.[cp.toString(16).toUpperCase()]
    const ast = ids ? parse(ids) : null
    const flat = ast ? flattenIds(ast) : null
    hit = flat && !isLeaf(flat) ? flat : null
    ctx.expandMemo.set(cp, hit)
  }
  return hit
}

const leafEq = (a: FlatLeaf, b: FlatLeaf): boolean =>
  a.type === 'char' ? b.type === 'char' && a.char === b.char : b.type === 'html' && a.code === b.code

/**
 * 单节点对单节点：通配符吞任意节点；组要求同轴且子序列对齐；
 * 一侧是叶、另一侧是组时，按叶的拆解式互认（⿳⺊日𡉀 的 𡉀 ↔ ⿱八土）。
 */
function matchNode(p: FlatItem, e: FlatItem, ctx: MatchCtx, depth: number): boolean {
  if (isWildcard(p)) return true
  if (isLeaf(p) && isLeaf(e)) return leafEq(p, e)
  if (isLeaf(p) || isLeaf(e)) {
    if (depth >= MAX_EXPAND_DEPTH) return false
    if (isLeaf(p)) {
      const x = expandOf(p, ctx)
      return !!x && matchNode(x, e, ctx, depth + 1)
    }
    const x = expandOf(e, ctx)
    return !!x && matchNode(p, x, ctx, depth + 1)
  }
  return p.type === e.type && matchSeq(p.type, p.kids, 0, p.kids.length, e.kids, 0, e.kids.length, ctx, depth)
}

/**
 * 同轴兄弟序列对齐：pk[pi..plim) ↔ ek[ei..elim)，两端都须恰好用尽。
 * 通配符槽吞连续 ≥1 个，具体槽对 1 个；某一侧的单叶与另一侧的同轴连续段
 * （≥2 段）互为拆解式时也认——axis 即这对序列的轴，拆解式的轴须与之一致。
 * 槽与节点并非一一对应（一槽可吃多节点，一个折叠叶也可吞多槽），可行性交给递归判定。
 */
function matchSeq(
  axis: string,
  pk: FlatItem[],
  pi: number,
  plim: number,
  ek: FlatItem[],
  ei: number,
  elim: number,
  ctx: MatchCtx,
  depth: number,
): boolean {
  if (pi === plim) return ei === elim
  const p = pk[pi]
  const rest = plim - pi - 1 // 其后各槽合共至少还需 1 个入口节点
  const limit = rest > 0 ? elim - 1 : elim // 本槽最多吃到 limit
  if (isWildcard(p)) {
    for (let take = 1; ei + take <= limit; take++) {
      if (matchSeq(axis, pk, pi + 1, plim, ek, ei + take, elim, ctx, depth)) return true
    }
    return false
  }
  if (ei >= elim) return false
  if (depth >= MAX_EXPAND_DEPTH) return false
  const e = ek[ei]
  if (matchNode(p, e, ctx, depth) && matchSeq(axis, pk, pi + 1, plim, ek, ei + 1, elim, ctx, depth)) {
    return true
  }
  const px = isLeaf(p) ? expandOf(p, ctx) : null
  const pSplices = !!px && px.type === axis
  // 模式叶（折叠式）↔ 入口同轴连续段（展开式）：模式 ⿳⺊日𡉀 ↔ 条目 ⿱⿳⺊日八土
  if (pSplices) {
    const first = px.kids[0]
    // 子对齐以「首节点对上」开头；首节点自己不会再横向吞段时可先行排除，免去整段回溯
    const strict = !isLeaf(first) || expandOf(first, ctx)?.type !== axis
    if (!strict || matchNode(first, e, ctx, depth + 1)) {
      for (let take = 2; ei + take <= limit; take++) {
        if (
          matchSeq(axis, px.kids, 0, px.kids.length, ek, ei, ei + take, ctx, depth + 1) &&
          matchSeq(axis, pk, pi + 1, plim, ek, ei + take, elim, ctx, depth)
        ) {
          return true
        }
      }
    }
  }
  // 入口叶（折叠式）↔ 模式同轴连续槽（展开式）：模式 ⿱⿳⺊日八土 ↔ 条目 ⿳⺊日𡉀
  if (plim - pi >= 2) {
    const ex = expandOf(e, ctx)
    // p 不横向吞段（组节点，或无同轴拆解式的叶）时，它必对上拆解式的首节点
    if (ex && ex.type === axis && (pSplices || matchNode(p, ex.kids[0], ctx, depth + 1))) {
      for (let k = 2; pi + k <= plim; k++) {
        if (
          matchSeq(axis, pk, pi, pi + k, ex.kids, 0, ex.kids.length, ctx, depth + 1) &&
          matchSeq(axis, pk, pi + k, plim, ek, ei + 1, elim, ctx, depth)
        ) {
          return true
        }
      }
    }
  }
  return false
}

function ctxFor(prepared: PreparedSearchIndex, fallback?: Record<string, string> | null): MatchCtx {
  const fb = fallback ?? null
  if (!fb) return { fallback: null, expandMemo: new Map() }
  let memo = prepared.expandMemo.get(fb)
  if (!memo) {
    memo = new Map()
    prepared.expandMemo.set(fb, memo)
  }
  return { fallback: fb, expandMemo: memo }
}

/**
 * 结构化匹配：模式与描述是否同一结构（同轴扁平 + 通配符吞连续部件）。
 * 传入兜底映射时，部件另与其拆解式互认。
 */
export function matchPattern(pattern: IDS, node: IDS, fallback?: Record<string, string> | null): boolean {
  const ctx: MatchCtx = { fallback: fallback ?? null, expandMemo: new Map() }
  return matchNode(flattenIds(pattern), flattenIds(node), ctx, 0)
}

let prepCache: { idx: UnicodeIndex; promise: Promise<PreparedSearchIndex> } | null = null
let freqCache: Promise<Map<string, number>> | null = null

/** 高频字频序表（加载失败按空表处理，仅影响排序） */
function loadFreqRank(): Promise<Map<string, number>> {
  freqCache ??= fetch(import.meta.env.BASE_URL + 'glyphs-frequent.txt')
    .then((r) => (r.ok ? r.text() : ''))
    .then((txt) => {
      const rank = new Map<string, number>()
      txt.split('\n').forEach((cp, i) => {
        if (cp.trim()) rank.set(cp.trim(), i)
      })
      return rank
    })
    .catch(() => new Map())
  return freqCache
}

const PARSE_CHUNK = 20000

/**
 * 预解析索引（单例，按 UnicodeIndex 对象身份缓存；测试可传入自制索引与频序表）。
 * 分块 + setTimeout 让出主线程，避免 110k 键解析阻塞页面交互。
 */
export function prepareSearchIndex(
  idx: UnicodeIndex,
  freqRank?: Map<string, number>,
): Promise<PreparedSearchIndex> {
  // 显式传入频序表（测试）不走缓存，避免同 idx 异频序的缓存陷阱
  if (!freqRank && prepCache?.idx === idx) return prepCache.promise
  const promise = (async () => {
    const freq = freqRank ?? (await loadFreqRank())
    const keys = Object.keys(idx.index)
    const entries: PreparedSearchIndex['entries'] = []
    let skipped = 0
    for (let start = 0; start < keys.length; start += PARSE_CHUNK) {
      const end = Math.min(start + PARSE_CHUNK, keys.length)
      for (let i = start; i < end; i++) {
        const ast = parse(keys[i])
        if (ast) entries.push({ ids: keys[i], ast, flat: flattenIds(ast), cands: idx.index[keys[i]] })
        else skipped++
      }
      await new Promise((r) => setTimeout(r, 0)) // 让出主线程
    }
    return {
      entries,
      skipped,
      freqRank: freq,
      strokes: new Map(Object.entries(idx.strokes ?? {})),
      expandMemo: new WeakMap(),
    }
  })()
  prepCache = { idx, promise }
  return promise
}

/**
 * 全扫描匹配。结果按笔画升序，同笔画内高频在前、码位升序；无笔画记录者（私用区）排末尾；
 * 同码位多条描述去重合并。
 * fontOnly=true 时仅保留 guji 小字字体 cmap 已收录的码位。
 * fallback 为兜底映射：传入后部件与其拆解式互认（见文件头）。
 */
export function searchByPattern(
  prepared: PreparedSearchIndex,
  pattern: IDS,
  opts?: { fontOnly?: boolean; fallback?: Record<string, string> | null },
): PatternHit[] {
  const fontOnly = opts?.fontOnly ?? false
  const ctx = ctxFor(prepared, opts?.fallback)
  const pat = flattenIds(pattern)
  const byCp = new Map<string, PatternHit>()
  for (const e of prepared.entries) {
    if (!matchNode(pat, e.flat, ctx, 0)) continue
    for (const [cp, f] of e.cands) {
      const inFont = f === 1
      if (fontOnly && !inFont) continue
      const hit = byCp.get(cp)
      if (hit) hit.idsAll.push(e.ids)
      else byCp.set(cp, { cp, inFont, ids: e.ids, idsAll: [e.ids], strokes: prepared.strokes.get(cp) ?? null })
    }
  }
  const rank = (cp: string): number => prepared.freqRank.get(cp) ?? 1e9
  return [...byCp.values()].sort(
    (a, b) =>
      (a.strokes ?? Infinity) - (b.strokes ?? Infinity) ||
      rank(a.cp) - rank(b.cp) ||
      parseInt(a.cp, 16) - parseInt(b.cp, 16),
  )
}
