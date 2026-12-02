import fs from 'node:fs'
import path from 'node:path'
import { execFile } from 'node:child_process'
import react, { reactCompilerPreset } from '@vitejs/plugin-react'
import babel from '@rolldown/plugin-babel'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig, type Plugin, type Connect, type ViteDevServer } from 'vite'
import { scanGridPlugin } from './scripts/scan-grid-plugin.ts'
import { datasetSavePlugin } from './scripts/dataset-save-plugin.ts'
import { frameReviewPlugin } from './scripts/frame-review-plugin.ts'
import { recordTiming, timingFile } from './scripts/flow-timing.ts'

const ANNOTATIONS_DIR = path.resolve(__dirname, '../../datasets/kangxi-gold/annotations')
// 草稿变动历史：每次保存的逐处改动追加到这里（格式见 datasets/kangxi-gold/edit-history/README.md）
const EDIT_HISTORY_DIR = path.resolve(__dirname, '../../datasets/kangxi-gold/edit-history')
const REPO = path.resolve(__dirname, '../..')
const PAGE_TOOL = path.join(REPO, 'tools', 'dataset', 'kangxi_page_tool.py')
const OUTLINE_TOOL = path.join(REPO, 'tools', 'dataset', 'kangxi_outline.py')
// 加页耗时记录（各动作的往返耗时；分步记录由 Python 侧写同一文件）
const TIMING_FILE = timingFile(REPO)
const TIMING_STEPS_MAX = 20

// 数据集动作桥接 kangxi_page_tool.py；crawl-heads/crawl-entry 只读本地库。
// add 缺数据时增量补抓，子进程最长 10 分钟，stdout 末行是 JSON。
// dataset-outline（卷部大纲）走单独的 kangxi_outline.py：只读爬取库，全书算一次约 4 秒、结果自带缓存文件。
// head-continuation 带上本页编辑缓冲（stdin），不写盘。
const PAGE_TEXT_LIMIT = 200_000
function datasetPageTool(): Plugin {
  // 此处 connect 类型的 res 即 NextHandleFunction 的第二参（有 statusCode/setHeader/end）
  const run = (
    script: string,
    args: string[],
    res: { statusCode: number; setHeader(k: string, v: string): void; end(body: string): void },
    input: string | undefined,
    meta: { action: string; page?: number },
  ) => {
    const started = Date.now()
    const child = execFile(
      'python3',
      [script, ...args],
      { cwd: REPO, timeout: 600_000, maxBuffer: 16 * 1024 * 1024 },
      (err, stdout) => {
        const lastLine = stdout.trim().split('\n').pop() ?? ''
        let payload: unknown
        try {
          payload = JSON.parse(lastLine)
        } catch {
          payload = { ok: false, error: err ? String(err.message) : `输出无法解析：${lastLine.slice(0, 200)}` }
        }
        const ok = !err && (payload as { ok?: boolean }).ok !== false
        res.statusCode = ok ? 200 : 400
        res.setHeader('content-type', 'application/json')
        res.setHeader('cache-control', 'no-store')
        res.end(JSON.stringify(payload))
        recordTiming(TIMING_FILE, {
          kind: 'http', action: meta.action, page: meta.page,
          total: Math.round((Date.now() - started) / 10) / 100, ok,
        })
      },
    )
    // 本页文本经 stdin 交给子进程；没给也要关上 stdin，否则读 stdin 的子命令会一直等
    child.stdin?.end(input ?? '')
  }
  const handle: Connect.NextHandleFunction = (req, res, next) => {
    if (req.method !== 'POST') {
      next()
      return
    }
    let body = ''
    req.setEncoding('utf8')
    req.on('data', (chunk: string) => {
      body += chunk
    })
    req.on('end', () => {
      let script = PAGE_TOOL
      let args: string[] | null = null
      let input: string | undefined
      let meta: { action: string; page?: number } = { action: 'invalid' }
      const reply = (status: number, payload: unknown) => {
        res.statusCode = status
        res.setHeader('content-type', 'application/json')
        res.setHeader('cache-control', 'no-store')
        res.end(JSON.stringify(payload))
      }
      try {
        const { action, page, status, codepoint, codepoints, text, preview, steps, chain, ok, setStatus } = JSON.parse(body) as {
          action?: unknown
          page?: unknown
          preview?: unknown
          status?: unknown
          codepoint?: unknown
          codepoints?: unknown
          text?: unknown
          steps?: unknown
          chain?: unknown
          ok?: unknown
          setStatus?: unknown
        }
        const pageOk = /^\d{1,4}$/.test(String(page))
        // 前端加页各步的耗时（src/lib/flow-timing.ts）：原样落盘，不起子进程
        if (action === 'timing' && pageOk && Array.isArray(steps) && steps.length <= TIMING_STEPS_MAX
          && steps.every(s => s && typeof s.name === 'string' && s.name.length <= 40
            && typeof s.secs === 'number' && Number.isFinite(s.secs))) {
          recordTiming(TIMING_FILE, {
            kind: 'browser', page: Number(page), chain: chain === 'advance' ? 'advance' : 'add',
            ok: ok !== false,
            total: Math.round((steps as { secs: number }[]).reduce((sum, s) => sum + s.secs, 0) * 100) / 100,
            steps,
          })
          reply(200, { ok: true })
          return
        }
        if (action === 'dataset-index') {
          args = ['dataset-index']
        } else if (action === 'dataset-outline') {
          // 卷部大纲：导航用，不带参数（清单范围由前端裁）
          script = OUTLINE_TOOL
          args = []
        } else if (action === 'crawl-glyphs' && Array.isArray(codepoints) && codepoints.length > 0 && codepoints.length <= 64
          && codepoints.every(cp => Number.isInteger(cp) && cp >= 1 && cp <= 0x10FFFF && !(cp >= 0xD800 && cp <= 0xDFFF))) {
          args = ['crawl-glyphs', '--codepoints', ...codepoints.map(String)]
        } else if (action === 'crawl-strokes' && Array.isArray(codepoints) && codepoints.length > 0 && codepoints.length <= 64
          && codepoints.every(cp => Number.isInteger(cp) && cp >= 1 && cp <= 0x10FFFF && !(cp >= 0xD800 && cp <= 0xDFFF))
          // page 可选：同一字头在书里几处收录时余画随页而异，按页位选卡（数据集页号即武英殿本页号）；给了就须有效
          && (page === undefined || (pageOk && Number(page) >= 1 && Number(page) <= 7738))) {
          args = ['crawl-strokes', '--codepoints', ...codepoints.map(String), ...(page === undefined ? [] : ['--page', String(page)])]
        } else if (action === 'add' && pageOk) {
          // 「格式化并初校」把「本页标签改为初校」并进加页请求：setStatus = { page, to }
          const relabel = setStatus as { page?: unknown; to?: unknown } | undefined
          const relabelArgs = (relabel && typeof relabel === 'object' && /^\d{1,4}$/.test(String(relabel.page))
            && typeof relabel.to === 'string' && /^[a-z]+$/.test(relabel.to))
            ? ['--set-status', String(relabel.page), relabel.to] : []
          args = ['add', '--page', String(page), ...relabelArgs]
        } else if (action === 'crawl-heads' && pageOk && Number(page) >= 1 && Number(page) <= 7738) {
          args = ['crawl-heads', '--page', String(page)]
        } else if (action === 'crawl-entry' && typeof codepoint === 'number' && Number.isInteger(codepoint)
          && codepoint >= 1 && codepoint <= 0x10FFFF && !(codepoint >= 0xD800 && codepoint <= 0xDFFF)) {
          args = ['crawl-entry', '--codepoint', String(codepoint)]
        } else if (action === 'status' && pageOk && typeof status === 'string' && /^[a-z]+$/.test(status)) {
          args = ['status', '--page', String(page), '--to', status]
        } else if (action === 'ocr-fold' && pageOk) {
          args = ['ocr-fold', '--page', String(page)]
        } else if (action === 'ocr-view' && pageOk) {
          args = ['ocr-view', '--page', String(page)]
        } else if (action === 'head-continuation' && pageOk) {
          args = ['head-continuation', '--page', String(page)]
          // 给了本页文本就用它（编辑缓冲）；缺省或超长时子进程读盘上的 .gj
          if (typeof text === 'string' && text.length <= PAGE_TEXT_LIMIT) input = text
        } else if (action === 'register-info' && pageOk) {
          // 书脑下半格（卷名、部首、余画、页码）：本页文本随请求带上，圈注一改余画就跟着变。
          // preview 是「补上待确定圈注之后」的本页文本：给了就一起带去，余画先按它显示（待确定样式）
          args = ['register-info', '--page', String(page)]
          if (typeof text === 'string' && text.length <= PAGE_TEXT_LIMIT) {
            input = typeof preview === 'string' && preview.length <= PAGE_TEXT_LIMIT && preview !== text
              ? JSON.stringify({ text, preview }) : text
          }
        }
        meta = { action: String(action), page: pageOk ? Number(page) : undefined }
      } catch {
        args = null
      }
      if (!args) {
        reply(400, { ok: false, error: '请求动作或参数无效（crawl-heads 需 page: 1–7738；crawl-entry 需有效整数 codepoint）' })
        return
      }
      run(script, args, res, input, meta)
    })
  }
  return {
    name: 'dataset-page-tool',
    apply: 'serve',
    configureServer(server: ViteDevServer) {
      // 单挂载点：Connect 会剥离挂载前缀，多端点靠 body.action 区分
      server.middlewares.use('/dataset/page-tool', handle)
    },
  }
}

// build 产物瘦身：public/dataset 是指向外置盘扫描图与金标目录的符号链接（dev 专用），
// vite 默认 public 拷贝会跟随符号链接实体复制（曾把 486M 扫描图拷进 dist 且随爬取增长）。
// 故关闭整目录拷贝，仅显式复制真正的静态资源（fonts/favicon/rules-test）。
function copyStaticAssets(): Plugin {
  return {
    name: 'copy-static-assets',
    apply: 'build',
    closeBundle() {
      const pub = path.resolve(__dirname, 'public')
      const out = path.resolve(__dirname, 'dist')
      for (const name of ['fonts', 'favicon.svg', 'rules-test.html']) {
        fs.cpSync(path.join(pub, name), path.join(out, name), { recursive: true })
      }
    },
  }
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    react(),
    babel({ presets: [reactCompilerPreset()] }),
    tailwindcss(),
    datasetSavePlugin({ annotationsDir: ANNOTATIONS_DIR, historyDir: EDIT_HISTORY_DIR }),
    datasetPageTool(),
    scanGridPlugin(REPO),
    frameReviewPlugin(REPO),
    copyStaticAssets(),
  ],
  build: {
    copyPublicDir: false,
  },
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
})
