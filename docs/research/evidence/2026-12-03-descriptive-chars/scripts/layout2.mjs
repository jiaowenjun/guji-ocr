// Flow layout per page (no warning gate): large rows + cells, for alignment against the measured grid.
import { readFileSync, writeFileSync } from 'node:fs';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';
const WORK = resolve(dirname(fileURLToPath(import.meta.url)), '..');  // 证据目录（数据文件所在）
const APP = '/Users/jwj/workspace/guji-ocr/apps/guji-preview-grid/src/';
const TOOLS = '/Users/jwj/workspace/guji-ocr/tools/dataset/';
const { readAnnotations } = await import(pathToFileURL(TOOLS + 'annotation_source.mjs').href);
const { layout3 } = await import(pathToFileURL(APP + 'ir/layout3.ts').href);
const { getPageFrame } = await import(pathToFileURL(APP + 'ir/page-frame.ts').href);
const { getItemBounds } = await import(pathToFileURL(APP + 'ir/layout-geometry.ts').href);
const rows = JSON.parse(readFileSync(WORK+'/rows.json', 'utf8'));
const pages = [...new Set(rows.filter(r => r.status === 'draft').map(r => r.page))];
const manifest = '/Users/jwj/workspace/guji-ocr/datasets/kangxi-gold/manifest.json';
const { records: sources } = readAnnotations(manifest, pages);
const out = {};
for (const rec of sources) {
  const laid = layout3(rec.ir)[0];
  const { cols, rows: nrows, colOffset } = getPageFrame(laid);
  const bands = laid.bands.map((b, bi) => {
    const left = laid.colStarts[bi] + colOffset;
    const items = b.items.map(i => { const bd = getItemBounds(i, laid.config); return { kind: i.kind, x: left + bd.x, y: bd.y, w: bd.width, h: bd.height, cells: i.kind === 'large' ? [i.text] : i.cells, text: i.kind === 'large' ? i.text : i.cells.join('') }; });
    return { bi, left, cols: b.cols, items, large: items.filter(i => i.kind === 'large' && i.text.trim()).map(i => i.y) };
  });
  out[rec.page] = { cols, rows: nrows, bands, diags: laid.diagnostics.map(d => `${d.severity}: ${d.message}`) };
}
writeFileSync(WORK+'/layout2.json', JSON.stringify(out));
for (const [p, v] of Object.entries(out)) console.log('@' + p, 'bands', v.bands.length, 'cols', v.cols, 'large', JSON.stringify(v.bands.map(b => b.large)), v.diags.filter(d => !d.startsWith('info')).slice(0, 1).join('|').slice(0, 80));
