export type Decision = 'same' | 'different' | 'uncertain'
export interface ReviewEntry { decision: Decision; note: string; reviewer: string; at: string }
export interface ReviewSummary {
  state: 'same-form-found' | 'incomplete' | 'uncertain' | 'not-found-in-reviewed-candidates'
  reviewed: number; total: number; remaining: number; same: string[]; uncertain: string[]
}
export interface SearchCandidate {
  key: string; font: string; cp: string; char: string; query: string; rank: number; score: number; image_url: string
}
export interface SearchJob {
  job_id: string
  state: 'queued' | 'running' | 'complete' | 'failed'
  message: string
  completed_fonts?: string[]
  total_fonts?: number
  seconds?: number
  search?: {
    checkpoint: 'A' | 'B'; ids: string; top_per_font_per_query: number
    queries: { name: string; image_url: string }[]
    fonts: { font: string; swept: number; blank: number }[]
    candidates: SearchCandidate[]
    checkpoint_a: { state: string; job_id?: string } | null
    cache_hits: string[]
    candidate_glyph_sha256?: string
    source_fonts: Record<string, string>
  }
  reviews?: { revision: number; decisions: Record<string, ReviewEntry> }
  summary?: ReviewSummary
}

export const summaryLabel: Record<ReviewSummary['state'], string> = {
  'same-form-found': '发现同形字 · 停止新增补录',
  incomplete: '尚未逐项复核完成',
  uncertain: '仍有存疑候选',
  'not-found-in-reviewed-candidates': '本次复核范围内未发现同形字',
}

export async function searchRequest<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api/font-search${path}`, body === undefined ? undefined : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('字体搜索服务未启动，请运行工坊本地开发服务')
  const result = await response.json()
  if (!response.ok) throw new Error(result.error || '字体搜索请求失败')
  return result as T
}

export function searchBinding(ids: string, checkpoint: 'A' | 'B', glyph?: string, fonts?: Record<string, string>): string {
  return JSON.stringify([ids, checkpoint, glyph ?? null, Object.entries(fonts ?? {}).sort()])
}
