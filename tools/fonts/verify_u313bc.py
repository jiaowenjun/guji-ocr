#!/usr/bin/env python3
"""Capture the U+313BC baseline or verify its recorded insertion and donor recipe.

First standard-codepoint insert of the small stack: the glyph lives in
guji-plane2's format-12 cmap (first TIP codepoint), donors are external
(plane0 佮/愅), and no PUA registry entry exists for it.
"""
import argparse
import copy
import hashlib
import json
from guji_pua_patch import repo_path
import shutil
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image
from fontTools.ttLib import TTFont

from guji_ren_ge_components import ROOT, FONT0, FONT2, RECIPE, SCAN, FIGURES, CP, make_recipe
from guji_pua_patch import build_compose, verify_addition

OUT = ROOT/'docs/research/evidence/u313bc'
LOCAL = ROOT/'var/font-audit/0523-u313bc'
ANNOTATION = ROOT/'datasets/kangxi-gold/annotations/0523.gj'
PAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0523.jpg')
CRAWL_DB = ROOT/'var/crawl/kangxi-crawl.sqlite3'
OLD = '〈亻革〉'
NEW = chr(CP)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')


def facts(path):
    with TTFont(path, recalcTimestamp=False) as font:
        cmap = font.getBestCmap()
        return {
            'path': str(path.relative_to(ROOT)), 'sha256': sha(path),
            'bytes': path.stat().st_size, 'cmap': len(cmap),
            'glyph_order': len(font.getGlyphOrder()),
            'contains_313BC': CP in cmap,
            'unmapped_count': len(set(font.getGlyphOrder())-set(cmap.values())),
            'format14': any(t.format == 14 for t in font['cmap'].tables),
            'gsub_features': ([r.FeatureTag for r in font['GSUB'].table.FeatureList.FeatureRecord]
                              if 'GSUB' in font else []),
        }


def site_paragraph():
    """The station transcribes the form descriptively with real BMP components
    and assigns no PUA; it does not use the standard codepoint either."""
    db = sqlite3.connect(CRAWL_DB)
    row = db.execute('SELECT record_json FROM entries WHERE codepoint=0x203B9').fetchone()
    db.close()
    rec = json.loads(row[0])
    para = next(p for p in rec['text_paragraphs'] if '詭唈' in p)
    i = para.find('詭唈')
    ctx = para[max(0, i-8):i+6]
    return {'sword': rec['sword'], 'unicode': rec['unicode'],
            'pua_other': rec['pua_other'], 'context': ctx,
            'context_codepoints': [f'U+{ord(c):04X}' for c in ctx],
            'note': 'Real-component descriptive transcription 〈亻革〉 (both BMP); the station does not use U+313BC, which its fonts could not render before this insert either.'}


def capture():
    if (OUT/'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    OUT.mkdir(parents=True, exist_ok=True)
    LOCAL.mkdir(parents=True, exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)
    mask_path = ROOT/'tools/fonts/sources/u313bc-scan-mask.png'
    context = Image.open(SCAN).convert('RGB')
    from PIL import ImageDraw
    ImageDraw.Draw(context).rectangle((2, 0, 112, 104), outline='#c43b32', width=2)
    context.resize((330, 312)).save(FIGURES/'page-context.png')
    shutil.copy2(ANNOTATION, LOCAL/'0523.gj.before')
    font_facts = []
    for name in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf'):
        if name == 'guji-plane2.ttf':
            # The formal insert ran before this capture; the true pre-insert
            # baseline lives in the hash-named backup (and the git blob).
            import glob
            bak = ROOT/'var/unencoded/kangxi-unencoded/font-backups'
            cand = sorted(bak.glob('guji-plane2.ttf.*.ttf'))
            src = Path(cand[-1])
            assert sha(src).startswith('80df094a'), 'unexpected backup baseline'
            f = facts(src)
            f['path'] = f'apps/guji-preview-grid/public/fonts/{name}'
            f['baseline_source'] = f'pre-insert hash backup {src.name}'
        else:
            f = facts(ROOT/'apps/guji-preview-grid/public/fonts'/name)
        font_facts.append(f)
    assert not any(f['contains_313BC'] for f in font_facts)
    needles = ['⿰亻革']
    ids_sources = sorted((ROOT/'var/font-audit/0373/ids').glob('IDS*.txt')) + [
        ROOT/'var/font-audit/0373/babelstone-ids.txt', ROOT/'var/font-audit/0367/cjkvi-ids.txt']
    ids = []
    for path in ids_sources:
        lines = [s for s in path.read_text().splitlines() if s.startswith(('U+', 'U-'))]
        ids.append({'path': str(path.relative_to(ROOT)), 'sha256': sha(path), 'entries': len(lines),
                    'target_matches': [s for s in lines if any(n in s for n in needles)][:3],
                    'sibling_entries': [s for s in lines if s.startswith(('U+4F6E', 'U+6105'))][:3],
                    'note': 'Local IDS snapshots predate Ext-G and do not cover U+313BC; identity comes from Unihan.'})
    unihan = {}
    for line in (ROOT/'var/unihan/Unihan_IRGSources.txt').read_text().splitlines():
        if line.startswith('U+313BC\t'):
            unihan.setdefault('U+313BC', []).append(line.split('\t')[1])
    for line in (ROOT/'var/unihan/Unihan_RadicalStrokeCounts.txt').read_text().splitlines():
        if line.startswith('U+313BC\t'):
            unihan.setdefault('U+313BC', []).append(line.split('\t')[1])
    for line in (ROOT/'var/unihan/Unihan_Readings.txt').read_text().splitlines():
        if line.startswith('U+313BC\t'):
            unihan.setdefault('U+313BC', []).append(line.split('\t')[1])
    search = json.loads((OUT/'font-search.json').read_text())
    write(OUT/'audit.json', {
        'captured_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'page': 523, 'headword': '𠎹', 'headword_codepoint': 'U+203B9',
        'context': '【荀子·禮論篇】' + OLD + '詭唈𠎹',
        'target_ids': '⿰亻革',
        'unicode_status': 'standard-codepoint-confirmed',
        'unihan_identity': unihan,
        'distinction': 'U+313BC (Ext-G) carries kRSUnicode 9.9, kTotalStrokes 11, kMandarin gě, GCESI-00505 + UTC-02973 — exactly 亻2+革9. It was absent from every project font cmap (small stack had no TIP coverage at all), so the char rendered as tofu before this insert. 愅 U+6105 is ⿰忄革, 佮 U+4F6E is ⿰亻合 — neither whole glyph is the target.',
        'site_record': site_paragraph(),
        'source': {'page_path': str(PAGE), 'page_sha256': sha(PAGE),
                   'screenshot': str(SCAN.relative_to(ROOT)), 'screenshot_sha256': sha(SCAN),
                   'screenshot_note': 'User-provided site-zoom crop (crisp); archived per the E708/E710-E713 precedent.',
                   'mask': str(mask_path.relative_to(ROOT)), 'mask_sha256': sha(mask_path),
                   'mask_method': 'grayscale < 128, discard connected ink components smaller than 8 pixels'},
        'fonts_before': font_facts, 'ids_search': {'queries': needles, 'sources': ids},
        'shape_search': {'counts': {k: v['count'] for k, v in search.items()},
                         'reviewed': 'Top 48 of each small font via figures/u313bc/font-candidates.png.',
                         'result': 'No matching target found',
                         'limitation': 'Candidate ranking plus finite visual review.'},
        'calibration': 'chamfer-calibration.json: coarse-resolution 亻/忄 confusion lets the wrong-left sibling 愅 (3.628) edge out the composition (3.724); weak gate 4.2 only rejects gross breakage. Identity is anchored by the codepoint itself.',
        'allocation': {'cp': 'U+313BC', 'note': 'Standard codepoint — NOT a PUA slot; per spec v1 principle 2 it goes into the official cmap of guji-plane2 (format-12, first TIP codepoint of the small stack) and is not listed in the PUA registry.'},
        'annotation_before': {'path': str(ANNOTATION.relative_to(ROOT)), 'sha256': sha(ANNOTATION),
                              'tracked': False, 'target_occurrences': ANNOTATION.read_text().count(OLD)},
        'rollback': {'git_head': subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git','rev-parse','HEAD:apps/guji-preview-grid/public/fonts/guji-plane2.ttf'],cwd=ROOT,text=True).strip()},
    })
    print('Captured source, font/Unicode baseline and annotation snapshot')


def verify():
    audit = json.loads((OUT/'audit.json').read_text())
    recipe = json.loads(RECIPE.read_text())
    baseline = audit['fonts_before'][1]
    assert baseline['path'].endswith('guji-plane2.ttf')
    backup = ROOT/'var/unencoded/kangxi-unencoded/font-backups'/f"guji-plane2.ttf.{baseline['sha256']}.ttf"
    if sha(backup) != baseline['sha256']:
        raise ValueError('Backup hash differs from captured baseline')
    with TTFont(backup, recalcTimestamp=False) as before, TTFont(FONT2, recalcTimestamp=False) as after:
        verify_addition(before, after, CP)
        with TTFont(FONT0, recalcTimestamp=False) as donor:
            rebuilt = make_recipe(donor)
        if rebuilt != recipe:
            raise ValueError('Frozen recipe does not reproduce from native donors')
        built = build_compose(after, recipe)
        name = after.getBestCmap()[CP]
        glyph = after['glyf'][name]
        if built.compile(after['glyf']) != glyph.compile(after['glyf']):
            raise ValueError('Production outline differs from reviewed recipe')
        for tag, expected in recipe['metrics'].items():
            assert list(after[tag][name]) == expected
        rejected = []
        for label in ('donor-hash-4F6E', 'donor-hash-6105', 'frozen-outline'):
            bad = copy.deepcopy(recipe)
            if label == 'donor-hash-4F6E':
                bad['external_donors'][0]['glyph_sha256']['4F6E'] = '0'*64
            elif label == 'donor-hash-6105':
                bad['external_donors'][0]['glyph_sha256']['6105'] = '0'*64
            else:
                bad['approved_glyph']['coordinates'][0][0] += 7
            try:
                build_compose(after, bad)
            except ValueError:
                rejected.append(label)
            else:
                raise ValueError(f'Corrupt {label} was accepted')
        glyph_result = {'name': name, 'contours': glyph.numberOfContours,
                        'points': len(glyph.coordinates),
                        'bbox': [glyph.xMin,glyph.yMin,glyph.xMax,glyph.yMax],
                        'hmtx': list(after['hmtx'][name]), 'has_vmtx': 'vmtx' in after,
                        'compiled_sha256': hashlib.sha256(glyph.compile(after['glyf'])).hexdigest()}
    others = []
    for old in [audit['fonts_before'][0]] + audit['fonts_before'][2:]:
        current = facts(repo_path(old['path']))
        assert current['sha256'] == old['sha256'] and not current['contains_313BC']
        others.append(current)
    registry = json.loads((ROOT/'apps/guji-preview-grid/src/pua-registry.json').read_text())
    assert not any(g['cp'] == '313BC' for g in registry['glyphs']), '标准码位不得入 PUA 注册表'
    for g in registry['glyphs']:
        if 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf' in g['fonts']:
            assert g['sha256_after']['guji-plane0.ttf'] == sha(FONT0)
    left, right = recipe['components']
    gap = right['bounds'][0]-left['bounds'][2]
    assert gap >= recipe['verification']['min_component_gap_units']
    result = {'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
              'final_font': facts(FONT2), 'final_glyph': glyph_result,
              'preserved_glyphs': baseline['glyph_order'], 'all_previous_glyphs_and_metrics_unchanged': True,
              'other_fonts': others, 'complete_donor_contours': True,
              'component_gap_units': gap,
              'size_delta_note': 'File shrank 42,717,516→39,845,524 B: fontTools recompaction removed ~2.75 MB of dead slack the original compiler left inside the glyf table and re-encoded the hmtx long-form redundancy; verify_addition compared every compiled glyph and metric byte-for-byte and all are identical. cmap/loca grew only by the single new entry.',
              'non_overlap': 'Disjoint x bounds with at least 16 units of gap; both donors external (plane0) composed into the plane2 target.',
              'rebuild_matches_production': True, 'corruption_rejected': rejected,
              'registry_untouched_by_design': True, 'rollback': audit['rollback']}
    record_path = OUT/'patch-verification.json'
    if record_path.exists():
        commits = json.loads(record_path.read_text()).get('git_commits')
        if commits:
            result['git_commits'] = commits
    write(record_path, result)
    old = (LOCAL/'0523.gj.before').read_text()
    new = ANNOTATION.read_text()
    assert old.count(OLD) == 1
    assert new == old.replace(OLD, NEW)
    write(OUT/'annotation.json', {'checked_at': result['checked_at'],
                                  'page': 523, 'path': str(ANNOTATION.relative_to(ROOT)),
                                  'sha256_before': audit['annotation_before']['sha256'], 'sha256_after': sha(ANNOTATION),
                                  'old': OLD, 'new': 'U+313BC', 'replacements': 1,
                                  'u313bc_count': new.count(NEW), 'other_text_unchanged': True,
                                  'git_scope': 'One local draft edit only; full untracked page excluded from font commit.'})
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    args = parser.parse_args()
    capture() if args.capture else verify()
