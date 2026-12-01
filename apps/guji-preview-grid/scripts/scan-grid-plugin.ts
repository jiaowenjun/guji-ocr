import { execFile } from 'node:child_process'
import path from 'node:path'
import { createReadStream, existsSync } from 'node:fs'
import type { Plugin } from 'vite'
import { recordTiming, timingFile } from './flow-timing.ts'

/** 独立测量原图；不读取草稿占格，不写标注，不依赖预先导出的 OCR 数据集。 */
export function scanGridPlugin(repo: string): Plugin {
  return {
    name: 'dataset-scan-grid',
    apply: 'serve',
    configureServer(server) {
      // One resolver owns both this image and its grid. A plain spread is served
      // from its original only for the face that file holds; the other face keeps
      // the site image and is never given the facing page's scan.
      server.middlewares.use('/dataset/scan-image', (req, res, next) => {
        if (req.method !== 'GET' && req.method !== 'HEAD') return next()
        const match = /^\/(\d{1,4})\.jpg$/.exec((req.url ?? '').split('?')[0])
        if (!match) { res.writeHead(400); res.end('扫描图页码无效'); return }
        execFile('python3', [path.join(repo, 'tools/dataset/scan_source.py'), match[1]],
          { cwd: repo, timeout: 10_000, maxBuffer: 65536 }, (error, stdout) => {
            if (res.destroyed) return
            let data: { ok?: boolean; path?: string; error?: string }
            try { data = JSON.parse(stdout) } catch { data = { error: error?.message } }
            if (error || !data.ok || !data.path) {
              res.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' })
              res.end(data.error ?? '扫描图不可用'); return
            }
            const stream = createReadStream(data.path)
            stream.on('error', () => {
              if (!res.headersSent) res.writeHead(404)
              res.end('扫描图不可用')
            })
            stream.on('open', () => {
              res.writeHead(200, { 'content-type': 'image/jpeg', 'cache-control': 'no-cache' })
              if (req.method === 'HEAD') { stream.destroy(); res.end() }
              else stream.pipe(res)
            })
            res.on('close', () => stream.destroy())
          })
      })
      for (const endpoint of ['scan-grid', 'body-frame']) {
        server.middlewares.use(`/dataset/${endpoint}`, (req, res, next) => {
          if (req.method !== 'POST') return next()
          let body = ''
          let tooLarge = false
          req.setEncoding('utf8')
          req.on('data', (chunk: string) => {
            if (tooLarge) return
            body += chunk
            if (body.length > 65536) {
              tooLarge = true
              res.writeHead(413, { 'content-type': 'application/json' })
              res.end(JSON.stringify({ ok: false, error: '字格行位请求过大' }))
            }
          })
          req.on('end', () => {
            if (tooLarge) return
            const started = Date.now()
            // 往返耗时入加页耗时记录（kind=http，action=scan-grid）；页码尽力取
            let timedPage: number | undefined
            let neural = false
            let original = false
            try {
              const request = JSON.parse(body)
              timedPage = Number(request.page) || undefined
              neural = Boolean(request.frame && request.frame !== 'rules' && request.frame.type !== 'rules')
              original = request.source === 'original'
            } catch { /* 无页码照常处理 */ }
            const neuralPython = path.join(repo, 'var/venvs/yolo-ocr/bin/python')
            const scanPython = path.join(repo, 'var/venvs/scan-grid/bin/python')
            const python = process.env.GUJI_SCAN_PYTHON ||
              (original && existsSync(scanPython) ? scanPython : neural && existsSync(neuralPython) ? neuralPython : 'python3')
            const args = [path.join(repo, 'tools/dataset/scan_grid.py'), ...(endpoint === 'body-frame' ? ['--frame-only'] : [])]
            const child = execFile(python, args,
              { cwd: repo, timeout: 30_000, maxBuffer: 1024 * 1024 }, (error, stdout) => {
                if (res.destroyed) return
                let result: { ok?: boolean; error?: string }
                try {
                  result = JSON.parse(stdout)
                } catch {
                  result = { ok: false, error: error?.message ?? '原图字格定位结果无法解析' }
                }
                const status = !error && result.ok ? 200 : 400
                recordTiming(timingFile(repo), {
                  kind: 'http', action: endpoint, page: timedPage,
                  total: Math.round((Date.now() - started) / 10) / 100, ok: status === 200,
                })
                res.writeHead(status, {
                  'content-type': 'application/json', 'cache-control': 'no-store',
                })
                res.end(JSON.stringify(result))
              })
            // 切页、关闭开关或继续编辑时终止过期计算。
            res.on('close', () => { if (!res.writableEnded) child.kill() })
            child.stdin?.on('error', () => { /* 进程启动失败/退出由 execFile 回调报告。 */ })
            child.stdin?.end(body)
          })
        })
      }
    },
  }
}
