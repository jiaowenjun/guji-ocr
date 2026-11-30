export interface ComposeRequest {
  ids: string
  use_recipe: boolean
  gap?: number
  ratio?: number | null
  choices?: Record<string, string>
}

export interface ComposeResult {
  generated_at: string
  source_fonts: Record<string, string>
  ids: string
  mode: 'reviewed-recipe' | 'composed'
  existing_cp: string | null
  outline: string
  svg: string
  recipe: Record<string, unknown>
  request: ComposeRequest
  preview_font: string
  archive: string
  warnings: string[]
  checks: { contours: number; points: number; production_ready: false }
  nodes: { address: string; ids: string; role: string; selected: string;
    options: { id: string; label: string }[] }[]
  identity: { note: string; candidates: { cp: string; char: string; fonts: string[]; project_recipe: boolean }[] }
}

export async function composeFont(request: ComposeRequest): Promise<ComposeResult> {
  const response = await fetch('/api/font-compose', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request),
  })
  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new Error('构字服务未启动。请在 IDS 工坊目录运行 npm run dev；静态预览仅支持查看。')
  }
  const result = await response.json()
  if (!response.ok) throw new Error(result.error || '生成失败')
  return result as ComposeResult
}

export function decodeBytes(base64: string): Uint8Array<ArrayBuffer> {
  return Uint8Array.from(atob(base64), (char) => char.charCodeAt(0))
}

export function downloadCandidate(name: string, data: string | Uint8Array<ArrayBuffer>, type: string): void {
  const url = URL.createObjectURL(new Blob([data], { type }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
