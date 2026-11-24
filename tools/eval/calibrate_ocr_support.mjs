#!/usr/bin/env node
// 渲染图「可疑额外内容」提示的全语料回放：对清单内每页跑前端同一份实现
// （guji-preview-grid/src/components/dataset/ocr-support.ts），统计各状态页被标出的段。
// 初校页是人工校对过的，上面的标记都是假阳性（多为 OCR 整段漏识）——改阈值或对齐
// 规则后必须重跑，并与 README 记录的数字对照。
//
// 用法（仓库根目录）：
//   python3 tools/dataset/ocr_text.py <<<'{"all":true}' | node tools/eval/calibrate_ocr_support.mjs [--json]
// 输入每项为 { page, status, whole, columns }（whole / columns 可为 null）。
import fs from 'node:fs';
import { registerHooks } from 'node:module';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const GRID = path.join(REPO, 'guji-preview-grid');
const ANNOTATIONS = path.join(REPO, 'kangxi-gold/annotations');

// 应用源码用 "@/" 别名与省略扩展名的相对导入；Node 直接跑 TypeScript 时在此补全。
registerHooks({
  resolve(specifier, context, next) {
    if (specifier.startsWith('@/')) {
      return next(pathToFileURL(path.join(GRID, 'src', `${specifier.slice(2)}.ts`)).href, context);
    }
    if (specifier.startsWith('.') && !/\.[a-z]+$/.test(specifier) && context.parentURL?.startsWith('file:')) {
      const base = fileURLToPath(new URL(specifier, context.parentURL));
      for (const ext of ['.ts', '.tsx']) {
        if (fs.existsSync(base + ext)) return next(pathToFileURL(base + ext).href, context);
      }
    }
    return next(specifier, context);
  },
});
const load = (rel) => import(pathToFileURL(path.join(GRID, rel)).href);
const { parseKangxiDocument } = await load('src/datasets/kangxi.ts');
const { layout3 } = await load('src/ir/layout3.ts');
const { findOcrExtra, ocrExtraMarks, pageStream } = await load('src/components/dataset/ocr-support.ts');

const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const results = (Array.isArray(input) ? input : [input]).map(({ page, status, whole, columns }) => {
  const doc = parseKangxiDocument(fs.readFileSync(path.join(ANNOTATIONS, `${String(page).padStart(4, '0')}.gj`), 'utf8'));
  const ocr = { whole: whole ?? null, columns: columns ?? null };
  const spans = findOcrExtra(pageStream(doc.pages[0]).map((c) => c.ch), ocr);
  return {
    page, status, ocr: { whole: Boolean(whole), columns: Boolean(columns) },
    spans: spans.map(({ text, bridge, sources }) => ({ len: [...text].length, bridge, sources, text })),
    marks: ocrExtraMarks(doc, layout3(doc)[0], ocr).length,
  };
});

if (process.argv.includes('--json')) {
  process.stdout.write(`${JSON.stringify(results, null, 1)}\n`);
} else {
  const tally = (status) => {
    const pages = results.filter((r) => r.status === status);
    const withOcr = pages.filter((r) => r.ocr.whole);
    const flagged = withOcr.filter((r) => r.spans.length);
    return `  ${status}：${pages.length} 页，有整页 OCR ${withOcr.length} 页；标出 ${flagged.length} 页、${flagged.reduce((n, r) => n + r.spans.length, 0)} 段（两路一致 ${flagged.flatMap((r) => r.spans).filter((s) => s.sources === 2).length} 段）`;
  };
  console.log('可疑额外内容提示回放：');
  for (const status of new Set(results.map((r) => r.status))) console.log(tally(status));
  for (const r of results.filter((r) => r.spans.length)) {
    for (const s of r.spans) {
      console.log(`  @${r.page} ${r.status} ${s.len} 字 bridge=${s.bridge} ${s.sources === 2 ? '两路' : '仅整页'} 色块 ${r.marks}：「${s.text.slice(0, 40)}${s.text.length > 40 ? '…' : ''}」`);
    }
  }
}
