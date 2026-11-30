import fs from 'node:fs'
import path from 'node:path'

/** 加页耗时的落盘：与 tools/dataset/run_timing.py 写同一个文件（logs/add-timing.jsonl），
 *  每次各追加一行。汇总看 `python3 tools/dataset/kangxi_page_tool.py add-timing`。
 *  kind=http 是 page-tool / scan-grid 请求的往返耗时（含 Python 进程启动），
 *  kind=browser 是前端各步（见 src/lib/flow-timing.ts）。写不上只少一条记录，不影响请求。 */
export function timingFile(repo: string): string {
  return path.join(repo, 'logs', 'add-timing.jsonl')
}

export function recordTiming(file: string, record: Record<string, unknown>): void {
  try {
    fs.mkdirSync(path.dirname(file), { recursive: true })
    fs.appendFileSync(file, JSON.stringify({ ts: new Date().toISOString(), ...record }) + '\n')
  } catch { /* 记录失败不影响请求 */ }
}
