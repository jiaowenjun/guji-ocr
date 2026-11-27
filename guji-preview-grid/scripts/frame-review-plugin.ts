import { execFile } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import type { Plugin } from 'vite'

/** Local-only review bridge; Python validates all source identities and writes. */
export function frameReviewPlugin(repo: string): Plugin {
  return {
    name: 'frame-corner-review',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use('/dataset/frame-review', (req, res) => {
        const reply = (status: number, body: unknown) => {
          res.statusCode = status
          res.setHeader('content-type', 'application/json; charset=utf-8')
          res.setHeader('cache-control', 'no-store')
          res.end(JSON.stringify(body))
        }
        if (req.method !== 'POST') return reply(405, { ok: false, error: 'POST required' })
        // JSON requests are same-origin. Reject cross-site form/fetch writes.
        if (!req.headers['content-type']?.startsWith('application/json')) return reply(415, { ok: false, error: 'JSON required' })
        const origin = req.headers.origin
        if (origin && origin !== `http://${req.headers.host}` && origin !== `https://${req.headers.host}`) {
          return reply(403, { ok: false, error: 'Origin mismatch' })
        }
        let body = '', tooLarge = false
        req.setEncoding('utf8')
        req.on('data', (chunk: string) => {
          if (tooLarge) return
          body += chunk
          if (body.length > 64_000) { tooLarge = true; reply(413, { ok: false, error: 'Request too large' }) }
        })
        req.on('end', () => {
          if (tooLarge) return
          const python = path.join(repo, 'var/venvs/yolo-ocr/bin/python')
          if (!fs.existsSync(python)) return reply(503, { ok: false, error: '请先准备 var/venvs/yolo-ocr（numpy、Pillow、OpenCV）' })
          const child = execFile(python, [path.join(repo, 'tools/dataset/frame_review.py')],
            { cwd: repo, timeout: 30_000, maxBuffer: 4 * 1024 * 1024 }, (error, stdout) => {
              try {
                const data = JSON.parse(stdout.trim())
                reply(data.conflict ? 409 : error || data.ok === false ? 400 : 200, data)
              } catch { reply(500, { ok: false, error: error?.message ?? '复核服务返回无效数据' }) }
            })
          child.stdin?.end(body)
        })
      })
    },
  }
}
