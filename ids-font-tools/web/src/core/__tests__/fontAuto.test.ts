import { afterEach, describe, expect, it, vi } from 'vitest'
import { autoOutcome, autoRequest } from '../fontAuto'

afterEach(() => vi.unstubAllGlobals())

describe('automatic font workflow', () => {
  it('distinguishes output, reuse and abstention from production publication', () => {
    expect(autoOutcome['trial-font-created']).toContain('试用')
    expect(autoOutcome['reused-existing']).toContain('无须')
    expect(autoOutcome.abstained).toContain('诊断')
  })
  it('starts screenshot-only jobs and preserves backend errors', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ job_id: 'test', state: 'queued' }), {
      status: 202, headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetch)
    expect((await autoRequest('', { screenshot: 'image' })).state).toBe('queued')
    expect(fetch.mock.calls[0][0]).toBe('/api/font-auto')
    fetch.mockResolvedValue(new Response(JSON.stringify({ error: '已有自动任务正在执行' }), {
      status: 409, headers: { 'Content-Type': 'application/json' },
    }))
    await expect(autoRequest('', {})).rejects.toThrow('已有自动任务')
  })
  it('does not mistake a static-host fallback for a running backend', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('<html/>', { headers: { 'Content-Type': 'text/html' } })))
    await expect(autoRequest('/id')).rejects.toThrow('本地开发服务')
  })
})
