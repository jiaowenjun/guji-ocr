import { execFile } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { createReadStream } from 'node:fs'
import { mkdir, readFile, writeFile, rename, stat } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import type { Plugin } from 'vite'

const JOB = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/

export function fontAutoPlugin(): Plugin {
  const root = fileURLToPath(new URL('../../../../', import.meta.url))
  const jobs = join(root, 'var/font-authoring/auto-jobs')
  let active = false
  const python = (args: string[], timeout = 30_000) => new Promise<string>((resolve, reject) => {
    execFile(process.env.GUJI_PYTHON || 'python3', ['tools/fonts/ids_font_auto.py', ...args],
      { cwd: root, timeout, maxBuffer: 4 * 1024 * 1024 },
      (error, stdout, stderr) => error ? reject(new Error(stderr.trim() || error.message)) : resolve(stdout))
  })
  return {
    name: 'guji-font-auto',
    configureServer(server) {
      server.middlewares.use('/api/font-auto', async (req, res) => {
        const reply = (status: number, value: unknown) => {
          res.statusCode = status
          res.setHeader('Content-Type', 'application/json; charset=utf-8')
          res.setHeader('Cache-Control', 'no-store')
          res.end(JSON.stringify(value))
        }
        if (req.headers.origin) {
          try {
            if (new URL(req.headers.origin).host !== req.headers.host) return reply(403, { error: '仅接受同源请求' })
          } catch { return reply(403, { error: '无效来源' }) }
        }
        const route = (req.url ?? '/').split('?')[0].split('/').filter(Boolean)
        const [id, action] = route
        if (route.length > 2 || (id && !JOB.test(id))) return reply(404, { error: '任务不存在' })
        try {
          if (req.method === 'GET' && id) {
            if (!action) return reply(200, JSON.parse(await python(['status', join(jobs, id)])))
            if (action !== 'download') return reply(404, { error: '未知操作' })
            const current = JSON.parse(await readFile(join(jobs, id, 'status.json'), 'utf8'))
            if (current.state !== 'complete') return reply(409, { error: '任务尚未完成' })
            const file = join(jobs, id, 'bundle.zip')
            const info = await stat(file)
            res.setHeader('Content-Type', 'application/zip')
            res.setHeader('Content-Length', info.size)
            res.setHeader('Content-Disposition', `attachment; filename="auto-font-${id}.zip"`)
            res.setHeader('Cache-Control', 'no-store')
            createReadStream(file).on('error', () => res.destroy()).pipe(res)
            return
          }
          if (req.method !== 'POST' || id) return reply(405, { error: '不支持的请求方法' })
          if (!req.headers['content-type']?.startsWith('application/json')) return reply(415, { error: '请求必须是 JSON' })
          if (active) return reply(409, { error: '已有自动任务正在执行' })
          let body = ''
          for await (const chunk of req) {
            body += chunk.toString()
            if (Buffer.byteLength(body) > 6_100_000) throw new Error('截图过大')
          }
          const request: unknown = JSON.parse(body)
          if (!request || typeof request !== 'object' || Array.isArray(request)) throw new Error('无效请求')
          // Recheck after reading the request body to avoid overlapping uploads.
          if (active) return reply(409, { error: '已有自动任务正在执行' })
          active = true
          const jobId = randomUUID()
          const folder = join(jobs, jobId)
          try {
            await mkdir(folder, { recursive: true })
            await writeFile(join(folder, 'request.json'), JSON.stringify(request), { flag: 'wx' })
            await writeFile(join(folder, 'status.json'), JSON.stringify({ state: 'queued', message: '准备自动处理截图' }))
            void python(['run', folder], 30 * 60_000).catch(async error => {
              const current = JSON.parse(await readFile(join(folder, 'status.json'), 'utf8'))
              if (!['complete', 'failed'].includes(current.state)) {
                const tmp = join(folder, `failure-${randomUUID()}.json`)
                await writeFile(tmp, JSON.stringify({ state: 'failed', message: String(error).replace(/^Error: /, '') }))
                await rename(tmp, join(folder, 'status.json'))
              }
            }).catch(error => server.config.logger.error(String(error))).finally(() => { active = false })
            return reply(202, { job_id: jobId, state: 'queued', message: '准备自动处理截图' })
          } catch (error) { active = false; throw error }
        } catch (error) {
          reply(400, { error: error instanceof Error ? error.message : String(error) })
        }
      })
    },
  }
}
