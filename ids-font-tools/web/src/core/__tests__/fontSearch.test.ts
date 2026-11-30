import { afterEach, describe, expect, it, vi } from 'vitest'
import { searchBinding, searchRequest, summaryLabel } from '../fontSearch'

afterEach(() => vi.unstubAllGlobals())

describe('font search evidence binding', () => {
  it('invalidates persisted job selection when the target, outline or font changes', () => {
    const one = searchBinding('⿰木火', 'B', 'shape1', { a: '1', b: '2' })
    expect(one).toBe(searchBinding('⿰木火', 'B', 'shape1', { b: '2', a: '1' }))
    expect(one).not.toBe(searchBinding('⿰木火', 'B', 'shape2', { a: '1', b: '2' }))
    expect(one).not.toBe(searchBinding('⿰木火', 'B', 'shape1', { a: '2', b: '2' }))
    expect(one).not.toBe(searchBinding('⿱木火', 'B', 'shape1', { a: '1', b: '2' }))
  })
  it('keeps incomplete and uncertain review separate from absence within the reviewed range', () => {
    expect(summaryLabel.incomplete).toContain('尚未')
    expect(summaryLabel.uncertain).toContain('存疑')
    expect(summaryLabel['same-form-found']).toContain('停止')
    expect(summaryLabel['not-found-in-reviewed-candidates']).toContain('本次复核范围')
  })
  it('surfaces backend errors and static-host fallback', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: '源字体已变化' }), {
      status: 400, headers: { 'Content-Type': 'application/json' },
    })))
    await expect(searchRequest('/id')).rejects.toThrow('源字体已变化')
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('<html/>', { headers: { 'Content-Type': 'text/html' } })))
    await expect(searchRequest('/id')).rejects.toThrow('本地开发服务')
  })
})
