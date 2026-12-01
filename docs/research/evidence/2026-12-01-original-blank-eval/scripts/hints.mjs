// 补 * 提示（findMissingStars）在新旧原图空格下的对比。
// node hints.mjs <oldScanDir> <newScanDir> <out.json> [--pages=a,b]
import { registerHooks } from 'node:module';
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
const root = '/Users/jwj/workspace/guji-ocr';
const src = resolve(root, 'apps/guji-preview-grid/src');
registerHooks({ resolve(specifier, context, nextResolve) {
  if (specifier.startsWith('@/')) specifier = pathToFileURL(resolve(src, specifier.slice(2))).href;
  try { return nextResolve(specifier, context); }
  catch (error) {
    if ((specifier.startsWith('.') || specifier.startsWith('file:')) && !/\.[a-z]+$/.test(specifier)) return nextResolve(`${specifier}.ts`, context);
    throw error;
  }
} });
const { parseKangxiDocument } = await import(`${src}/datasets/kangxi.ts`);
const { layout3 } = await import(`${src}/ir/layout3.ts`);
const { findMissingStars } = await import(`${src}/components/dataset/missing-stars.ts`);
const [oldDir, newDir, outPath] = process.argv.slice(2);
const only = process.argv.find(a => a.startsWith('--pages='))?.slice(8).split(',').map(Number);
const manifest = JSON.parse(readFileSync(resolve(root, 'datasets/kangxi-gold/manifest.json'), 'utf8'));
// 两个偏移之间只有不占格的字符（标点、换行、空白、书名括号）即等价落点
const NONCELL = /^[\s。，、·"“”：:《》【】〔〕]*$/u;
const same = (text, p, k) => NONCELL.test(text.slice(Math.min(p, k), Math.max(p, k)));
const run = (text, grid) => { const doc = parseKangxiDocument(text); return findMissingStars(doc, layout3(doc)[0], grid, text); };
// 正文里的 * 与全角空格（跳过页码行与 // 注释）
function starOffsets(text) {
  const out = []; let at = 0;
  for (const line of text.split('\n')) {
    if (!/^\s*@\d+/.test(line)) {
      const ci = line.indexOf('//'); const body = ci >= 0 ? line.slice(0, ci) : line;
      for (let i = 0; i < body.length; i++) if (body[i] === '*' || body[i] === '　') out.push(at + i);
    }
    at += line.length + 1;
  }
  return out;
}
// 源码偏移 → 原稿渲染页上的小格（band 从右数，col 0=左，row 从上）
function cellOf(doc, page, k) {
  for (const band of doc.pages[0].bands) for (const line of band.lines) {
    const cp = (line.cpSrcs ?? []).indexOf(k);
    if (cp < 0) continue;
    for (const [bi, b] of page.bands.entries()) for (const it of b.items) {
      if (it.kind !== 'run' || it.lineId !== line.id) continue;
      const i = it.rawRanges.findIndex(([s, e]) => s <= cp && cp < Math.max(e, s + 1));
      if (i >= 0) return { band: bi, col: it.c, row: it.r + i };
    }
  }
  return null;
}
const pages = [];
for (const entry of manifest.pages.filter(p => p.status === 'first' && (!only || only.includes(p.page)))) {
  const stem = String(entry.page).padStart(4, '0');
  const grids = [oldDir, newDir].map(d => resolve(d, `${stem}.json`)).map(f => existsSync(f) ? JSON.parse(readFileSync(f, 'utf8')) : null);
  if (!grids.every(g => g?.ok)) continue;
  const text = readFileSync(resolve(root, 'datasets/kangxi-gold/annotations', `${stem}.gj`), 'utf8');
  if (!/[^\s@\d]/.test(text.replace(/^\s*@\d+.*$/m, ''))) continue;
  const rec = { page: entry.page, base: [], del: [] };
  for (const grid of grids) {
    const h = run(text, grid);
    rec.base.push(h.map(x => ({ at: x.insertAt, end: x.rangeEnd, certain: x.certain, count: x.count, scan: x.scan })));
  }
  const gdoc = parseKangxiDocument(text), gpage = layout3(gdoc)[0];
  const stats = { unpairedBands: [], stretches: [] };
  { const d = parseKangxiDocument(text); findMissingStars(d, layout3(d)[0], grids[1], text, stats); }
  rec.unpaired = stats.unpairedBands;
  for (const k of starOffsets(text)) {
    const edited = text.slice(0, k) + text.slice(k + 1);
    const r = { k, ch: text.slice(Math.max(0, k - 2), k + 3), cell: cellOf(gdoc, gpage, k) };
    grids.forEach((grid, gi) => {
      const h = run(edited, grid);
      const exact = h.some(x => x.certain && same(edited, x.insertAt, k));
      const range = !exact && h.some(x => !x.certain && (same(edited, x.insertAt, k) || same(edited, x.rangeEnd, k) || (x.insertAt <= k && k <= x.rangeEnd)));
      r[gi ? 'new' : 'old'] = exact ? 'exact' : range ? 'range' : 'miss';
      r[gi ? 'newN' : 'oldN'] = h.length;
    });
    rec.del.push(r);
  }
  pages.push(rec);
  if (pages.length % 50 === 0) console.log(pages.length, entry.page);
}
writeFileSync(outPath, JSON.stringify(pages));
console.log('pages', pages.length);
