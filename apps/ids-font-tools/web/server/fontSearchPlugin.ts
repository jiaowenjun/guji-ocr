import { execFile } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { mkdir, readFile, writeFile, rename } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import type { Plugin } from 'vite'

const JOB = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/

export function fontSearchPlugin(): Plugin {
  const root = fileURLToPath(new URL('../../../../', import.meta.url))
  const jobs = join(root, 'var/font-authoring/search-jobs')
  let active = false
  const python = (args: string[], timeout = 30_000) => new Promise<string>((resolve, reject) => {
    execFile(process.env.GUJI_PYTHON || 'python3', ['tools/fonts/ids_font_search.py', ...args],
      { cwd: root, timeout, maxBuffer: 32 * 1024 * 1024 },
      (error, stdout, stderr) => error ? reject(new Error(stderr.trim() || error.message)) : resolve(stdout))
  })
  return {
    name: 'guji-font-search',
    configureServer(server) {
      server.middlewares.use('/api/font-search', async (req, res) => {
        const reply = (status: number, value: unknown) => {
          res.statusCode = status
          res.setHeader('Content-Type', 'application/json; charset=utf-8')
          res.setHeader('Cache-Control', 'no-store')
          res.end(JSON.stringify(value))
        }
        const origin = req.headers.origin
        if (origin) {
          try {
            if (new URL(origin).host !== req.headers.host) return reply(403, { error: '仅接受同源请求' })
          } catch { return reply(403, { error: '无效来源' }) }
        }
        const route = (req.url ?? '/').split('?')[0].split('/').filter(Boolean)
        const [id, action] = route
        if (route.length > 2 || (id && !JOB.test(id))) return reply(404, { error: '搜索任务不存在' })
        try {
          if (req.method === 'GET' && id && !action) {
            return reply(200, JSON.parse(await python(['status', join(jobs, id)])))
          }
          if (req.method !== 'POST') return reply(405, { error: '不支持的请求方法' })
          if (!req.headers['content-type']?.startsWith('application/json')) return reply(415, { error: '请求必须是 JSON' })
          let body = ''
          const limit = !id ? 6_100_000 : 8192
          for await (const chunk of req) {
            body += chunk.toString()
            if (Buffer.byteLength(body) > limit) throw new Error('请求过大')
          }
          const payload: unknown = JSON.parse(body)
          if (!payload || typeof payload !== 'object' || Array.isArray(payload)) throw new Error('无效请求')
          if (!id) {
            if (active) return reply(409, { error: '已有字体搜索正在运行，请等待完成后再开始' })
            active = true
            const jobId = randomUUID()
            const folder = join(jobs, jobId)
            try {
              await mkdir(folder, { recursive: true })
              await writeFile(join(folder, 'request.json'), JSON.stringify(payload), { flag: 'wx' })
              await writeFile(join(folder, 'status.json'), JSON.stringify({ state: 'queued', message: '等待开始扫描' }))
              // The worker persists progress/results; polling is independent of this connection.
              void python(['run', folder], 20 * 60_000).catch(async error => {
                const current = JSON.parse(await readFile(join(folder, 'status.json'), 'utf8'))
                if (current.state !== 'complete' && current.state !== 'failed') {
                  const tmp = join(folder, `failure-${randomUUID()}.json`)
                  await writeFile(tmp, JSON.stringify({ state: 'failed', message: String(error).replace(/^Error: /, '') }))
                  await rename(tmp, join(folder, 'status.json'))
                }
              }).catch(error => server.config.logger.error(`字体搜索失败：${String(error)}`)).finally(() => { active = false })
              return reply(202, { job_id: jobId, state: 'queued', message: '等待开始扫描' })
            } catch (error) { active = false; throw error }
          }
          if (action === 'review') return reply(200, JSON.parse(await python(['review', join(jobs, id), '--review', JSON.stringify(payload)])))
          if (action === 'export') return reply(200, JSON.parse(await python(['export', join(jobs, id)])))
          return reply(404, { error: '未知的搜索操作' })
        } catch (error) {
          reply(400, { error: error instanceof Error ? error.message : String(error) })
        }
      })
    },
  }
}
