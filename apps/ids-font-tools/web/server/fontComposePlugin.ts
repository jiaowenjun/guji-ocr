import { execFile } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import type { Plugin } from 'vite'

/** Local development endpoint. A request can only create a disposable candidate. */
export function fontComposePlugin(): Plugin {
  let running = false
  const root = fileURLToPath(new URL('../../../../', import.meta.url))
  return {
    name: 'guji-font-compose',
    configureServer(server) {
      server.middlewares.use('/api/font-compose', async (req, res) => {
        const reply = (status: number, value: unknown) => {
          res.statusCode = status
          res.setHeader('Content-Type', 'application/json; charset=utf-8')
          res.setHeader('Cache-Control', 'no-store')
          res.end(JSON.stringify(value))
        }
        if (req.method !== 'POST') return reply(405, { error: '请通过构字面板生成候选' })
        if (!req.headers['content-type']?.startsWith('application/json')) {
          return reply(415, { error: '请求必须是 JSON' })
        }
        // Reject cross-origin requests, including a remote page targeting localhost.
        const origin = req.headers.origin
        if (origin) {
          try {
            if (new URL(origin).host !== req.headers.host) return reply(403, { error: '仅接受同源请求' })
          } catch { return reply(403, { error: '无效来源' }) }
        }
        if (running) return reply(409, { error: '另一个候选正在生成，请稍后再试' })
        running = true
        let body = ''
        try {
          for await (const chunk of req) {
            body += chunk.toString()
            if (Buffer.byteLength(body) > 16_384) throw new Error('请求过大')
          }
          const request: unknown = JSON.parse(body)
          if (!request || typeof request !== 'object' || Array.isArray(request)) throw new Error('无效请求')
          const output = await new Promise<string>((resolve, reject) => {
            execFile(process.env.GUJI_PYTHON || 'python3',
              ['tools/fonts/ids_font_compose.py', 'json', '--request', JSON.stringify(request)],
              { cwd: root, timeout: 120_000, maxBuffer: 4 * 1024 * 1024 },
              (error, stdout, stderr) => error ? reject(new Error(stderr.trim() || error.message)) : resolve(stdout))
          })
          reply(200, JSON.parse(output))
        } catch (error) {
          reply(400, { error: error instanceof Error ? error.message : String(error) })
        } finally {
          running = false
        }
      })
    },
  }
}
