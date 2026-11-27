// Read-only inventory of available layout supervision; does not build image labels.
// Run: node docs/research/evidence/2026-11-27-layout-model-plan/audit.mjs
import { readFileSync, writeFileSync, readdirSync, existsSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../../../..');
const { readAnnotations } = await import(resolve(root, 'tools/dataset/annotation_source.mjs'));
const { exportLayout } = await import(resolve(root, 'tools/dataset/export_ocr_layout.mjs'));
const manifestPath = resolve(root, 'kangxi-gold/manifest.json');
const bytes = readFileSync(manifestPath);
const manifest = JSON.parse(bytes);
const counts = {};
for (const e of manifest.pages) counts[e.status] = (counts[e.status] ?? 0) + 1;
const entries = manifest.pages.filter(e => ['first', 'final'].includes(e.status));
const { records, config, assertUnchanged } = readAnnotations(manifestPath, entries.map(e => e.page));
const imagesDir = resolve(dirname(manifestPath), manifest.images_dir);
const byPage = new Map(entries.map(e => [e.page, e]));
const rows = [], errors = [];
for (const record of records) {
  const entry = byPage.get(record.page);
  try {
    const p = exportLayout(record.source, record.page, config, record);
    rows.push({ page: record.page, source_sha256: record.source_sha256,
      image_sha256_manifest: entry.sha256, image_exists: existsSync(resolve(imagesDir, entry.image)),
      width: entry.width, height: entry.height, cols: p.cols, rows: p.rows,
      bands: p.bands.length, empty_bands: p.bands.filter(b => b.empty).length,
      small_glyph_slots: p.glyphs.filter(g => g.size_class === 'small').length,
      large_glyph_slots: p.glyphs.filter(g => g.size_class === 'large' && !g.circled).length,
      circled_slots: p.glyphs.filter(g => g.circled).length,
      centered_small_slots: p.glyphs.filter(g => g.size_class === 'small' && !Number.isInteger(g.grid_bbox[0])).length,
      explicit_gap_slots: p.gaps.length,
      small_gap_slots: p.gaps.filter(g => g.grid_bbox[2] - g.grid_bbox[0] === 1).length,
      book_fragments: p.decorations.filter(g => g.kind === 'book_title').length,
    });
  } catch (e) { errors.push({ page: record.page, error: e.message }); }
}
assertUnchanged();
if (!readFileSync(manifestPath).equals(bytes)) throw Error('Manifest changed during audit');
const sumKeys = ['bands','empty_bands','small_glyph_slots','large_glyph_slots','circled_slots',
  'centered_small_slots','explicit_gap_slots','small_gap_slots','book_fragments'];
const totals = Object.fromEntries(sumKeys.map(k => [k, rows.reduce((n,r) => n + r[k], 0)]));
const pagesWith = Object.fromEntries(sumKeys.slice(1).map(k => [k, rows.filter(r => r[k] > 0).length]));
const emptySourcePages = rows.filter(r => r.small_glyph_slots + r.large_glyph_slots + r.circled_slots === 0).map(r => r.page);
const bandCounts = {};
for (const r of rows) bandCounts[r.bands] = (bandCounts[r.bands] ?? 0) + 1;
const reviewedFiles = readdirSync(resolve(root,'kangxi-gold/scan-reviews')).filter(n => n.endsWith('.json'));
const oldPath = resolve(root,'var/datasets/kangxi-ocr/manifest.json');
const old = existsSync(oldPath) ? JSON.parse(readFileSync(oldPath)) : null;
const report = { date: '2026-11-27', audited_at: new Date().toISOString(),
  head: execFileSync('git',['rev-parse','HEAD'],{cwd:root,encoding:'utf8'}).trim(),
  manifest_sha256: createHash('sha256').update(bytes).digest('hex'),
  manifest_counts: counts, manifest_total: manifest.pages.length,
  manifest_page_range: [Math.min(...manifest.pages.map(e=>e.page)),Math.max(...manifest.pages.map(e=>e.page))],
  eligible_pages: entries.length, layout_export_success: rows.length,
  layout_export_errors: errors, source_input_range: [Math.min(...entries.map(e=>e.page)),Math.max(...entries.map(e=>e.page))],
  nonempty_transcriptions: rows.length - emptySourcePages.length, empty_source_pages: emptySourcePages,
  content_band_count_histogram: bandCounts, missing_image_pages: rows.filter(r=>!r.image_exists).map(r=>r.page),
  totals, pages_with: pagesWith, review_json_files: reviewedFiles,
  old_dataset: old ? { built_at: old.built_at, pages: old.pages.length } : null,
  notes: ['IR counts, not human-reviewed scan geometry.',
    'No OCR, scan-grid inference, image hashing, dataset rebuilding or annotation mutation.',
    'centered_small_slots is based on fractional grid x, not image recognition.',
    'explicit gaps exclude unused page capacity; circled slots have no character-class target in the proposed task.',
    'An empty transcription is not evidence of a blank image or a negative layout sample.',
    'Exported bands represent annotated content bands, not automatically all 8 physical page bands.'],
  sources: ['tools/dataset/export_ocr_layout.mjs','tools/dataset/annotation_source.mjs','kangxi-gold/dataset-config.json']
    .map(p => ({path:p,sha256:createHash('sha256').update(readFileSync(resolve(root,p))).digest('hex')})),
  pages: rows };
writeFileSync(resolve(here,'inventory.json'), JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify({...report,pages:undefined,sources:undefined},null,2));
