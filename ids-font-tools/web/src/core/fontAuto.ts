export interface AutoJob {
  job_id: string
  state: 'queued' | 'running' | 'complete' | 'failed'
  message: string
  step?: string
  progress?: { step: string; message: string; at: string }[]
  svg?: string
  result?: {
    outcome: 'reused-existing' | 'trial-font-created' | 'abstained'
    ids?: string; cp?: string; font?: string; identity_status?: string
    render_distance?: number; source_fonts_current: boolean
    recognition: { method: string; ranked?: { ids: string; render_distance: number }[] }
    limits?: string[]
  }
}

export const autoOutcome = {
  'reused-existing': '已有字形 · 无须重复补字',
  'trial-font-created': '完整试用字体已生成',
  abstained: '超出本地识别能力 · 已保存诊断',
}

export async function autoRequest(path: string, body?: unknown): Promise<AutoJob> {
  const response = await fetch(`/api/font-auto${path}`, body === undefined ? undefined : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('自动构字服务未启动，请运行本地开发服务')
  const data = await response.json()
  if (!response.ok) throw new Error(data.error || '自动构字失败')
  return data
}
