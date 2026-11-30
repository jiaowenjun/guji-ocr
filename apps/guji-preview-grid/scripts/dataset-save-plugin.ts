import fs from 'node:fs'
import path from 'node:path'
import { createHash } from 'node:crypto'
import type { Connect, Plugin, ViteDevServer } from 'vite'
import type { DocChange, EditOp } from '../src/components/editor/edit-ops.ts'

// 数据集对照页的保存回写与草稿变动历史：POST /dataset/save { page, content, changes?, reason? }
// content 写回 datasets/kangxi-gold/annotations/NNNN.gj；changes 是编辑器自上次保存以来的逐处改动，
// 核对无误后逐条追加到 datasets/kangxi-gold/edit-history/NNNN.jsonl（格式见该目录的 README）。

/** 历史记录的字段有不兼容改动时递增 */
const HISTORY_VERSION = 1

/** 链的起点：此后各条改动都从这份全文出发。历史文件的第一条，或 .gj 在编辑器之外
 *  被改过（脚本、git、另一个标签页）之后的第一条 */
export interface HistoryBaseline {
  v: typeof HISTORY_VERSION
  k: 'baseline'
  t: number
  hash: string
  text: string
}

/** 编辑器里的一步：把 ops 按顺序施行到上一条记录的状态上 */
export interface HistoryEdit {
  v: typeof HISTORY_VERSION
  k: 'edit'
  t: number
  event: string | null
  ops: EditOp[]
  hash: string
}

/** 没有逐处改动的整篇改写：直接给出改写后的全文 */
export interface HistoryText {
  v: typeof HISTORY_VERSION
  k: 'text'
  t: number
  reason: string
  hash: string
  text: string
}

export type HistoryRecord = HistoryBaseline | HistoryEdit | HistoryText

export const textHash = (text: string): string =>
  createHash('sha256').update(text, 'utf8').digest('hex')

/** 按顺序施行若干处改动；位置越界或不是整数就抛错 */
export function applyOps(text: string, ops: readonly EditOp[]): string {
  let out = text
  for (const { from, to, insert } of ops) {
    if (!Number.isInteger(from) || !Number.isInteger(to) || from < 0 || to < from || to > out.length
      || typeof insert !== 'string') {
      throw new Error(`改动位置越界：${from}–${to}（文本长度 ${out.length}）`)
    }
    out = out.slice(0, from) + insert + out.slice(to)
  }
  return out
}

/** 请求里的 changes 只信结构对的；其余当作没有逐处改动 */
function changesOf(value: unknown): DocChange[] {
  if (!Array.isArray(value)) return []
  const changes: DocChange[] = []
  for (const change of value) {
    if (!change || typeof change !== 'object' || !Array.isArray(change.ops)) continue
    const ops: EditOp[] = []
    for (const op of change.ops) {
      if (!op || typeof op !== 'object' || typeof op.insert !== 'string') continue
      ops.push({ from: Number(op.from), to: Number(op.to), insert: op.insert })
    }
    if (ops.length) {
      changes.push({ ops, event: typeof change.event === 'string' ? change.event : null, t: Number(change.t) || 0 })
    }
  }
  return changes
}

/** 这次保存该往历史里记什么。
 *  changes 能从磁盘上的文本一步步得到 content，就逐条记下；对不上（另一个标签页先写过、
 *  客户端丢了细节）或本来就没有（格式化、恢复的缓冲），就记一份全文。 */
export function planHistory(input: {
  disk: string
  content: string
  changes?: readonly DocChange[]
  reason?: string | null
  /** 历史文件最后一条记录的 hash；null 表示还没有历史 */
  lastHash: string | null
  now: number
}): HistoryRecord[] {
  const { disk, content, changes, now } = input
  if (content === disk && !changes?.length) return []
  const records: HistoryRecord[] = []
  const diskHash = textHash(disk)
  if (input.lastHash !== diskHash) {
    records.push({ v: HISTORY_VERSION, k: 'baseline', t: now, hash: diskHash, text: disk })
  }
  let state = disk
  let verified = false
  const hashes: string[] = []
  if (changes?.length) {
    try {
      for (const change of changes) {
        state = applyOps(state, change.ops)
        hashes.push(textHash(state))
      }
      verified = state === content
    } catch {
      verified = false
    }
  }
  if (verified && changes) {
    changes.forEach((change, i) => {
      records.push({
        v: HISTORY_VERSION, k: 'edit', t: change.t || now, event: change.event, ops: change.ops, hash: hashes[i],
      })
    })
  } else {
    records.push({
      v: HISTORY_VERSION, k: 'text', t: now,
      reason: input.reason ?? (changes?.length ? 'unverified' : 'replace'),
      hash: textHash(content), text: content,
    })
  }
  return records
}

const historyFile = (dir: string, stem: string) => path.join(dir, `${stem}.jsonl`)

/** 历史文件最后一条记录的 hash；文件不存在、是空的或读不了返回 null */
function lastHash(file: string): string | null {
  try {
    const lines = fs.readFileSync(file, 'utf8').split('\n')
    for (let i = lines.length - 1; i >= 0; i--) {
      try {
        const record = JSON.parse(lines[i]) as { hash?: unknown }
        if (record && typeof record.hash === 'string') return record.hash
      } catch {
        /* 末行写到一半（进程被杀）：跳过 */
      }
    }
  } catch {
    /* 读不了就当没有历史：正文照常保存，缺的起点由随后的追加补上 */
  }
  return null
}

export interface SaveOutcome {
  file: string
  /** .gj 内容有没有变（缓冲与磁盘同形时什么都不写） */
  changed: boolean
  /** 记入历史的条数 */
  recorded: number
  /** .gj 已写回，但历史没记上时的原因 */
  historyError?: string
}

/** 保存一页。页码、首行的校验不过就抛错，错误信息原样给编辑器看 */
export function saveAnnotation(options: {
  annotationsDir: string
  historyDir: string
  page: unknown
  content: unknown
  changes?: unknown
  reason?: unknown
  now?: number
}): SaveOutcome {
  const { annotationsDir, historyDir } = options
  const stem = /^\d{3,4}$/.test(String(options.page)) ? String(options.page).padStart(4, '0') : ''
  const file = stem ? path.join(annotationsDir, `${stem}.gj`) : ''
  if (!file || path.dirname(file) !== annotationsDir || !fs.existsSync(file)) {
    throw new Error(`页码不在数据集内：${String(options.page)}`)
  }
  const content = String(options.content ?? '')
  const firstLine = content.split('\n').map((l) => l.trim()).find((l) => l.length > 0) ?? ''
  if (firstLine !== `@${Number(stem)}`) {
    throw new Error(`内容首行应为 @${Number(stem)}，实际是 ${firstLine.slice(0, 20) || '(空)'}`)
  }

  const disk = fs.readFileSync(file, 'utf8')
  const changes = changesOf(options.changes)
  const reason = typeof options.reason === 'string' ? options.reason : null
  const history = historyFile(historyDir, stem)
  const now = options.now ?? Date.now()
  const records = planHistory({ disk, content, changes, reason, now, lastHash: lastHash(history) })
  const outcome: SaveOutcome = { file, changed: content !== disk, recorded: 0 }
  if (outcome.changed) fs.writeFileSync(file, content, 'utf8')
  if (records.length) {
    try {
      fs.mkdirSync(historyDir, { recursive: true })
      fs.appendFileSync(history, records.map((record) => `${JSON.stringify(record)}\n`).join(''))
      outcome.recorded = records.length
    } catch (err) {
      // 正文已经在磁盘上；历史缺这一段不该让编辑器以为没保存上
      outcome.historyError = err instanceof Error ? err.message : String(err)
    }
  }
  return outcome
}

/** 依历史重放：每条记录之后的全文。改动施行不了或与记录的 hash 不符时抛错 */
export function replayHistory(lines: readonly string[]): Array<{ record: HistoryRecord; text: string }> {
  const states: Array<{ record: HistoryRecord; text: string }> = []
  let text: string | null = null
  lines.forEach((line, i) => {
    if (!line.trim()) return
    const record = JSON.parse(line) as HistoryRecord
    if (record.v !== HISTORY_VERSION) throw new Error(`第 ${i + 1} 行版本不符：${String(record.v)}`)
    if (record.k === 'baseline' || record.k === 'text') {
      text = record.text
    } else {
      if (text === null) throw new Error(`第 ${i + 1} 行的改动之前没有起点`)
      text = applyOps(text, record.ops)
    }
    if (textHash(text) !== record.hash) throw new Error(`第 ${i + 1} 行与记录的 hash 不符`)
    states.push({ record, text })
  })
  return states
}

/** 仅 dev 生效（configureServer 只在 dev server 运行）。写回目标限定在给定的标注目录内，
 *  已存在的 NNNN.gj，内容首行必须仍是 @同页码。 */
export function datasetSavePlugin(options: { annotationsDir: string; historyDir: string }): Plugin {
  const { annotationsDir, historyDir } = options
  const handler: Connect.NextHandleFunction = (req, res, next) => {
    if (req.method !== 'POST') {
      next()
      return
    }
    let body = ''
    req.setEncoding('utf8')
    req.on('data', (chunk: string) => {
      body += chunk
    })
    req.on('end', () => {
      const send = (status: number, payload: unknown) => {
        res.statusCode = status
        res.setHeader('content-type', 'application/json')
        res.end(JSON.stringify(payload))
      }
      try {
        const { page, content, changes, reason } = JSON.parse(body) as {
          page?: unknown
          content?: unknown
          changes?: unknown
          reason?: unknown
        }
        const outcome = saveAnnotation({ annotationsDir, historyDir, page, content, changes, reason })
        send(200, { ok: true, ...outcome })
      } catch (err) {
        send(400, { ok: false, error: err instanceof Error ? err.message : String(err) })
      }
    })
  }

  return {
    name: 'dataset-save',
    apply: 'serve',
    configureServer(server: ViteDevServer) {
      server.middlewares.use('/dataset/save', handler)
    },
  }
}
