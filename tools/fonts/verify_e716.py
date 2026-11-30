#!/usr/bin/env python3
"""Capture the E716 baseline or verify its recorded insertion and donor recipe.

First top-bottom composition of the series, and the third station-transcription
divergence (after E712/E715): the station writes 〈丷下丅〉 (丷 above a hook-less
丅) where the woodblock shows a 丁 with a small hook.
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

from PIL import Image, ImageDraw
from fontTools.ttLib import TTFont

from guji_ba_ding_components import ROOT, FONT0, FONT2, RECIPE, SCAN, FIGURES, CP, make_recipe
from guji_pua_patch import build_compose, verify_addition

OUT = ROOT/'docs/research/evidence/e716'
LOCAL = ROOT/'var/font-audit/0582-e716'
ANNOTATION = ROOT/'datasets/kangxi-gold/annotations/0582.gj'
PAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0582.jpg')
CRAWL_DB = ROOT/'var/crawl/kangxi-crawl.sqlite3'
# The station's descriptive form, spelled from code points on purpose.
OLD = ''.join(chr(int(h, 16)) for h in ['3008', '4E37', '4E0B', '4E05', '3009'])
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
            'contains_E716': CP in cmap,
            'unmapped_count': len(set(font.getGlyphOrder())-set(cmap.values())),
            'format14': any(t.format == 14 for t in font['cmap'].tables),
            'gsub_features': ([r.FeatureTag for r in font['GSUB'].table.FeatureList.FeatureRecord]
                              if 'GSUB' in font else []),
        }


def site_paragraph():
    """The station's own record carries the form the user judged wrong; kept
    verbatim as the divergence evidence."""
    db = sqlite3.connect(CRAWL_DB)
    row = db.execute('SELECT record_json FROM entries WHERE codepoint=0x516E').fetchone()
    db.close()
    rec = json.loads(row[0])
    para = next(p for p in rec['text_paragraphs'] if '歐陽氏' in p)
    i = para.find('俗作')
    ctx = para[i:i+8]
    return {'sword': rec['sword'], 'unicode': rec['unicode'],
            'pua_other': rec['pua_other'], 'context': ctx,
            'context_codepoints': [f'U+{ord(c):04X}' for c in ctx],
            'station_form': '〈丷下丅〉 — 丷 U+4E37 above 丅 U+4E05 (no hook), a positional description written with real BMP characters',
            'note': 'Third station-transcription divergence after E712 and E715. The user judged the hook-less 丅 a mis-transcription and supplied the woodblock crop.'}


def unihan_lines(code):
    tag = f'U+{code:X}'
    out = {}
    for name in ('Unihan_IRGSources.txt', 'Unihan_RadicalStrokeCounts.txt', 'Unihan_Readings.txt'):
        path = ROOT/'var/unihan'/name
        if path.exists():
            out[name] = [line for line in path.read_text().splitlines() if line.startswith(tag + '\t')]
    return out


def capture():
    if (OUT/'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    OUT.mkdir(parents=True, exist_ok=True)
    LOCAL.mkdir(parents=True, exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)
    mask_path = ROOT/'tools/fonts/sources/e716-scan-mask.png'
    context = Image.open(SCAN).convert('RGB')
    ImageDraw.Draw(context).rectangle((3, 8, 101, 120), outline='#c43b32', width=2)
    context.resize((324, 364)).save(FIGURES/'page-context.png')
    shutil.copy2(ANNOTATION, LOCAL/'0582.gj.before')
    font_facts = [facts(ROOT/'apps/guji-preview-grid/public/fonts'/name) for name in
                  ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')]
    assert not any(f['contains_E716'] for f in font_facts)
    ids_sources = sorted((ROOT/'var/font-audit/0373/ids').glob('IDS*.txt')) + [
        ROOT/'var/font-audit/0373/babelstone-ids.txt', ROOT/'var/font-audit/0367/cjkvi-ids.txt']
    ids = []
    for path in ids_sources:
        lines = [s for s in path.read_text().splitlines() if s.startswith(('U+', 'U-'))]
        ids.append({'path': str(path.relative_to(ROOT)), 'sha256': sha(path), 'entries': len(lines),
                    'target_matches': [s for s in lines if '⿱丷丁' in s],
                    # Component-based exhaust: every IDS that has 丷 over something, or both 丷 and 丁.
                    'ids_with_丷_on_top': [s for s in lines if '⿱丷' in s],
                    'ids_with_丷_and_丁': [s for s in lines if '丷' in s and '丁' in s],
                    'donor_entries': [s for s in lines if s.startswith(('U+827C', 'U-00020503'))]})
    search = json.loads((OUT/'font-search.json').read_text())
    tracked = subprocess.run(['git', 'ls-files', '--error-unmatch', str(ANNOTATION.relative_to(ROOT))],
                             cwd=ROOT, capture_output=True).returncode == 0
    write(OUT/'audit.json', {
        'captured_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'page': 582, 'headword': '兮', 'headword_codepoint': 'U+516E',
        'context': '【史記·樂書】高祖過沛，詩三侯之章。【註】索隱曰：沛詩有三兮，故曰三侯，卽大風歌。【韻會】歐陽氏曰：俗作' + OLD + '。',
        'target_ids': '⿱丷丁',
        'unicode_status': 'independent-codepoint-not-confirmed',
        'unihan_identity': {'station_char_丅_U+4E05': unihan_lines(0x4E05),
                            'target_component_丁_U+4E01': unihan_lines(0x4E01)},
        'transcription_divergence': {
            'station': '〈丷下丅〉 — 丷 U+4E37 above 丅 U+4E05, no hook',
            'user': '〈丷丁〉 i.e. ⿱丷丁 — the woodblock vertical ends in a small leftward hook; the user states the station form is a mis-transcription',
            'corroboration': [
                'The user-provided woodblock crop shows the vertical thickening toward the left at its foot (the hook of 丁), not a plain 丅 end.',
                'CHISE 艼 U+827C = ⿱艹丁, so 艼\'s lower half is exactly a 丁 — matches the user donor instruction.',
                'chamfer-calibration.json: the composition scores 2.046 against the crop while 𠔃 (same top, 丂 below) scores 7.082.',
            ],
            'limitation': 'No encoded glyph carries a hook-less 丷-over-vertical form, so neither the component search nor the scan score can arbitrate the hook itself; that rests on the user reading of the woodblock.',
        },
        'distinction': 'No encoded character has IDS ⿱丷丁 in the local CHISE snapshot (Basic + Ext-B). Nearest encoded relative: 亇 U+4E87 (CHISE ⿱[CDP-8DD8]亅; in this font a single top stroke over a 丁-like body) — the woodblock shows two top strokes (丷), so 亇 differs by one stroke. Other ⿱丷X entries pair 丷 with another component: 𠔃 ⿱丷丂, 𢆉 ⿱丷干, 弚 ⿱丷弔, 兯 ⿱丷𰆊, 兰, 兾, 单, 并, 曾, 酋 and the Ext-B 𠔄/𠬠/𠮦/𡇤/𡇷/𡈤/𡰤.',
        'near_neighbor': {'char': '亇', 'cp': 'U+4E87', 'ids': '⿱&CDP-8DD8;亅',
                          'why_not_target': 'Single top stroke; the woodblock crop and the user transcription have two (丷).',
                          'patcher_metric_score': 3.050, 'composition_score': 2.046},
        'site_record': site_paragraph(),
        'source': {'page_path': str(PAGE), 'page_sha256': sha(PAGE),
                   'screenshot': str(SCAN.relative_to(ROOT)), 'screenshot_sha256': sha(SCAN),
                   'screenshot_note': 'User-provided site-zoom crop (crisp); archived per the E708/E710-E715 precedent.',
                   'mask': str(mask_path.relative_to(ROOT)), 'mask_sha256': sha(mask_path),
                   'mask_method': 'grayscale < 128, discard connected ink components smaller than 8 pixels'},
        'fonts_before': font_facts, 'ids_search': {'queries': ['⿱丷丁'], 'sources': ids},
        'shape_search': {'counts': {k: v['count'] for k, v in search.items()},
                         'reviewed': 'Top 48 of each small font via figures/e716/font-candidates.png; the plane0 leader 亇 U+4E87 was rendered and scored separately as the nearest encoded relative.',
                         'result': 'No matching target found',
                         'limitation': 'Candidate ranking plus finite visual review; not manual examination of every glyph or proof of global Unicode absence.'},
        'calibration': 'chamfer-calibration.json: composition 2.046 is the best of every control; nearest is the encoded relative 亇 3.050, then 𢆉 3.760, 艼 with the wrong top 4.642, bottom-only 5.829, 丁 standalone 6.285, 平 6.367, 𠔃 7.082, headword 兮 8.318, top-only 21.584; gate 2.6.',
        'allocation': {'cp': 'E716', 'note': 'E701, E704-E715 occupied; E702/E703 reserved historical slots; E716 absent from all four cmap tables.'},
        'annotation_before': {'path': str(ANNOTATION.relative_to(ROOT)), 'sha256': sha(ANNOTATION),
                              'tracked': tracked, 'target_occurrences': ANNOTATION.read_text().count(OLD)},
        'rollback': {'git_head': subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git','rev-parse','HEAD:apps/guji-preview-grid/public/fonts/guji-plane0.ttf'],cwd=ROOT,text=True).strip()},
    })
    print('Captured source, font/Unicode baseline and annotation snapshot')


def verify():
    audit = json.loads((OUT/'audit.json').read_text())
    recipe = json.loads(RECIPE.read_text())
    baseline = audit['fonts_before'][0]
    backup = ROOT/'var/unencoded/kangxi-unencoded/font-backups'/f"guji-plane0.ttf.{baseline['sha256']}.ttf"
    if sha(backup) != baseline['sha256']:
        raise ValueError('Backup hash differs from captured baseline')
    with TTFont(backup, recalcTimestamp=False) as before, TTFont(FONT0, recalcTimestamp=False) as after:
        verify_addition(before, after, CP)
        with TTFont(FONT2, recalcTimestamp=False) as donor:
            rebuilt = make_recipe(after, donor)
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
        for label in ('donor-hash-827C', 'donor-hash-20503', 'frozen-outline'):
            bad = copy.deepcopy(recipe)
            if label == 'donor-hash-827C':
                bad['donor_glyph_sha256']['827C'] = '0'*64
            elif label == 'donor-hash-20503':
                bad['external_donors'][0]['glyph_sha256']['20503'] = '0'*64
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
                        'hmtx': list(after['hmtx'][name]), 'vmtx': list(after['vmtx'][name]),
                        'compiled_sha256': hashlib.sha256(glyph.compile(after['glyf'])).hexdigest()}
    others = []
    for old in audit['fonts_before'][1:]:
        current = facts(repo_path(old['path']))
        assert current['sha256'] == old['sha256'] and not current['contains_E716']
        others.append(current)
    registry = json.loads((ROOT/'apps/guji-preview-grid/src/pua-registry.json').read_text())
    entry = next(g for g in registry['glyphs'] if g['cp'] == 'E716')
    for g in registry['glyphs']:
        if str(FONT0.relative_to(ROOT)) in g['fonts']:
            assert g['sha256_after'][FONT0.name] == sha(FONT0)
    ver = recipe['verification']
    for key in ('measured_part_gap_units', 'measured_left_dot_gap_units'):
        assert ver['min_part_gap_units'] <= ver[key] <= ver['max_part_gap_units'], key
    top, bottom = recipe['components']
    assert min(top['bounds'][2], bottom['bounds'][2]) > max(top['bounds'][0], bottom['bounds'][0])
    result = {'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
              'operation': entry['history'][-1], 'final_font': facts(FONT0), 'final_glyph': glyph_result,
              'preserved_glyphs': baseline['glyph_order'], 'all_previous_glyphs_and_metrics_unchanged': True,
              'other_fonts': others, 'complete_donor_contours': True,
              'part_gap_units': {'right_stroke_to_horizontal': ver['measured_part_gap_units'],
                                 'left_dot_to_horizontal': ver['measured_left_dot_gap_units'],
                                 'donor_𠔃_reference': ver['donor_reference_gaps_units'],
                                 'gate': [ver['min_part_gap_units'], ver['max_part_gap_units']]},
              'structure': 'Top-bottom composition: the 丷 stays strictly above the horizontal stroke and within the donor 𠔃\'s own spacing of it; no separation gate applies as in left-right cases.',
              'rebuild_matches_production': True, 'corruption_rejected': rejected,
              'registry_shared_hashes_match': True, 'rollback': audit['rollback']}
    record_path = OUT/'patch-verification.json'
    if record_path.exists():
        commits = json.loads(record_path.read_text()).get('git_commits')
        if commits:
            result['git_commits'] = commits
    write(record_path, result)
    old = (LOCAL/'0582.gj.before').read_text()
    new = ANNOTATION.read_text()
    assert old.count(OLD) == 1
    assert new == old.replace(OLD, NEW)
    write(OUT/'annotation.json', {'checked_at': result['checked_at'],
                                  'page': 582, 'path': str(ANNOTATION.relative_to(ROOT)),
                                  'sha256_before': audit['annotation_before']['sha256'], 'sha256_after': sha(ANNOTATION),
                                  'old': OLD, 'old_codepoints': [f'U+{ord(c):04X}' for c in OLD],
                                  'new': 'U+E716', 'replacements': 1,
                                  'E716_count': new.count(NEW), 'other_text_unchanged': True,
                                  'station_wrong_char_丅_remaining': new.count(chr(0x4E05)),
                                  'git_scope': 'One local edit on the draft page; left for the proofreading batch, not included in the font commit.'})
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    args = parser.parse_args()
    capture() if args.capture else verify()
