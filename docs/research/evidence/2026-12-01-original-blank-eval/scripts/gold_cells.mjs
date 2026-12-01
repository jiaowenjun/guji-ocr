// Gold occupancy for first-proofread pages, same rules as compareBlankCells (scan-grid.ts).
// node gold_cells.mjs out.json
import { registerHooks } from 'node:module';
import { readFileSync, writeFileSync } from 'node:fs';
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
const { getItemBounds } = await import(`${src}/ir/layout-geometry.ts`);
const { getPageFrame } = await import(`${src}/ir/page-frame.ts`);
const manifest = JSON.parse(readFileSync(resolve(root, 'datasets/kangxi-gold/manifest.json'), 'utf8'));
const out = [];
for (const entry of manifest.pages.filter(p => p.status === 'first')) {
  const stem = String(entry.page).padStart(4, '0');
  let page;
  try {
    const doc = parseKangxiDocument(readFileSync(resolve(root, 'datasets/kangxi-gold/annotations', `${stem}.gj`), 'utf8'));
    page = layout3(doc)[0];
  } catch (e) { out.push({ page: entry.page, error: String(e) }); continue; }
  const { cols, rows, colOffset } = getPageFrame(page);
  if (cols !== 16 || rows !== 24 || page.config.largeCols !== 2 || page.config.largeRows !== 2) { out.push({ page: entry.page, error: `frame ${cols}x${rows}` }); continue; }
  // state: E = empty (no item), S = star/whitespace cell, T = text, L = large, C = centred (halfShift) text
  const grid = Array.from({ length: cols }, () => Array.from({ length: rows }, () => ({ s: 'E', ch: '' })));
  page.bands.forEach((band, bi) => {
    for (const item of band.items) {
      const b = getItemBounds(item, page.config);
      const left = page.colStarts[bi] + colOffset + b.x;
      const texts = item.kind === 'large' ? [item.text] : item.cells;
      texts.forEach((text, i) => {
        const top = b.y + i, bottom = top + (item.kind === 'large' ? b.height : 1);
        const blank = item.kind !== 'large' && !text.trim();
        for (let x = Math.max(0, Math.floor(left)); x < Math.min(cols, Math.ceil(left + b.width)); x++)
          for (let y = Math.max(0, top); y < Math.min(rows, bottom); y++) {
            const g = grid[x][y];
            if (g.s === 'L') continue;
            if (item.kind === 'large') { g.s = 'L'; g.ch = text; }
            else if (blank) { if (g.s === 'E') { g.s = 'S'; g.ch = text; } }
            else { g.s = item.halfShift ? 'C' : 'T'; g.ch = text; }
          }
      });
    }
  });
  out.push({ page: entry.page, cells: grid.map(col => col.map(g => g.s + g.ch)) });
}
writeFileSync(process.argv[2], JSON.stringify(out));
console.log(out.length, out.filter(p => p.error).length, 'errors');
