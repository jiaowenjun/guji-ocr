#!/usr/bin/env python3
"""Capture the E715 baseline or verify its recorded insertion and donor recipe.

Second station-transcription divergence (after E712): the station writes
〈亻𡿸〉 (U+21FF8) where the woodblock shows ⿰亻𡿺. Both glyphs are recorded
verbatim in the audit; the replacement target in the draft is the station's
U+21FF8 form.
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

from guji_ren_nao_components import ROOT, FONT0, RECIPE, SCAN, FIGURES, make_recipe
from guji_pua_patch import build_compose, verify_addition

OUT = ROOT/'docs/research/evidence/e715'
LOCAL = ROOT/'var/font-audit/0452-e715'
ANNOTATION = ROOT/'datasets/kangxi-gold/annotations/0452.gj'
PAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0452.jpg')
CRAWL_DB = ROOT/'var/crawl/kangxi-crawl.sqlite3'
CP = 0xE715
STATION_WRONG = 0x21FF8   # 𡿸, IDS ⿳巛一囚 — what the station (and the draft) wrote
RIGHT_PART = 0x21FFA      # 𡿺, IDS ⿱巛囟 — what the woodblock shows
OLD = '〈亻' + chr(STATION_WRONG) + '〉'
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
            'contains_E715': CP in cmap,
            'unmapped_count': len(set(font.getGlyphOrder())-set(cmap.values())),
            'format14': any(t.format == 14 for t in font['cmap'].tables),
            'gsub_features': ([r.FeatureTag for r in font['GSUB'].table.FeatureList.FeatureRecord]
                              if 'GSUB' in font else []),
        }


def site_paragraph():
    """The station's own record carries the form the user judged wrong; kept
    verbatim as the divergence evidence."""
    db = sqlite3.connect(CRAWL_DB)
    row = db.execute('SELECT record_json FROM entries WHERE codepoint=0x344E').fetchone()
    db.close()
    rec = json.loads(row[0])
    para = next(p for p in rec['text_paragraphs'] if '姓苑' in p)
    i = para.find('姓苑')
    ctx = para[i:i+8]
    return {'sword': rec['sword'], 'unicode': rec['unicode'],
            'pua_other': rec['pua_other'], 'context': ctx,
            'context_codepoints': [f'U+{ord(c):04X}' for c in ctx],
            'station_uses': f'U+{STATION_WRONG:04X}',
            'note': 'Station writes 〈亻𡿸〉 with the real encoded character U+21FF8 (IDS ⿳巛一囚, kIRG_GSource GKX-0324.14). The user judged this a mis-transcription and supplied the woodblock crop: the bottom-right is 囟 (frame with crossing inner strokes), not 囚 and not the headword 㑎\'s empty frame 囗. Second station-transcription divergence after E712.'}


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
    mask_path = ROOT/'tools/fonts/sources/e715-scan-mask.png'
    context = Image.open(SCAN).convert('RGB')
    ImageDraw.Draw(context).rectangle((3, 8, 104, 112), outline='#c43b32', width=2)
    context.resize((360, 360)).save(FIGURES/'page-context.png')
    shutil.copy2(ANNOTATION, LOCAL/'0452.gj.before')
    font_facts = [facts(ROOT/'apps/guji-preview-grid/public/fonts'/name) for name in
                  ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')]
    assert not any(f['contains_E715'] for f in font_facts)
    needles = ['⿰亻𡿺']
    prefixes = ('U+21FF8', 'U-00021FF8', 'U+21FFA', 'U-00021FFA', 'U+60F1')
    ids_sources = sorted((ROOT/'var/font-audit/0373/ids').glob('IDS*.txt')) + [
        ROOT/'var/font-audit/0373/babelstone-ids.txt', ROOT/'var/font-audit/0367/cjkvi-ids.txt']
    ids = []
    for path in ids_sources:
        lines = [s for s in path.read_text().splitlines() if s.startswith(('U+', 'U-'))]
        ids.append({'path': str(path.relative_to(ROOT)), 'sha256': sha(path), 'entries': len(lines),
                    'target_matches': [s for s in lines if any(n in s for n in needles)],
                    'component_entries': [s for s in lines if s.startswith(prefixes)],
                    # Component-based exhaust: every encoded IDS that contains 囟 or 巛,
                    # which a literal search for ⿰亻𡿺 alone would miss in decomposed form.
                    'component_bearing_entries': {'囟': [s for s in lines if '囟' in s],
                                                  '巛': [s for s in lines if '巛' in s]}})
    search = json.loads((OUT/'font-search.json').read_text())
    tracked = subprocess.run(['git', 'ls-files', '--error-unmatch', str(ANNOTATION.relative_to(ROOT))],
                             cwd=ROOT, capture_output=True).returncode == 0
    write(OUT/'audit.json', {
        'captured_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'page': 452, 'headword': '㑎', 'headword_codepoint': 'U+344E', 'headword_order': 1,
        'context': '【集韻】乃老切，音腦。姓也。【姓苑】作' + OLD + '。',
        'target_ids': '⿰亻𡿺',
        'unicode_status': 'independent-codepoint-not-confirmed',
        'unihan_identity': {'station_form_U+21FF8': unihan_lines(STATION_WRONG),
                            'right_part_U+21FFA': unihan_lines(RIGHT_PART)},
        'transcription_divergence': {
            'station': '〈亻𡿸〉 — 亻 + U+21FF8 (CHISE ⿳巛一囚)',
            'user': '〈亻𡿺〉 — 亻 + U+21FFA (CHISE ⿱巛囟); the user states the station form is a mis-transcription',
            'corroboration': [
                'CHISE lists 惱 U+60F1 as ⿰忄𡿺, so 惱\'s right half is exactly the required component (matches the user donor instruction).',
                'Rendered comparison: the headword 㑎\'s bottom-right is an empty frame 囗; the station form 𡿸 has 人 inside a frame under an extra 一; 惱\'s right half and the woodblock both show 囟 with crossing inner strokes.',
                'chamfer-calibration.json: composition 4.088 versus the station form 5.637 with an identical 亻.',
            ],
            'limitation': 'Stroke reading of a small woodblock crop is the user\'s judgement; the render comparison and score agree with it but are corroboration, not independent proof.',
        },
        'distinction': 'No encoded character has IDS ⿰亻𡿺 or its decomposed form ⿰亻⿱巛囟 in the local CHISE snapshot (Basic + Ext-B). Nearest encoded relative: 𠈈 U+20208 = ⿰亻囟, which lacks the 巛 on top. Other confusables: 㑎 U+344E (⿰亻 with 巛 over an empty 囗) and 𡿸 U+21FF8 (⿳巛一囚); both differ in the bottom-right component.',
        'near_neighbor': {'char': '𠈈', 'cp': 'U+20208', 'ids': '⿰亻囟',
                          'why_not_target': 'The woodblock crop shows three 巛 strokes above the 囟; 𠈈 has no 巛.'},
        'site_record': site_paragraph(),
        'source': {'page_path': str(PAGE), 'page_sha256': sha(PAGE),
                   'screenshot': str(SCAN.relative_to(ROOT)), 'screenshot_sha256': sha(SCAN),
                   'screenshot_note': 'User-provided site-zoom crop (crisp); archived per the E708/E710-E714 precedent.',
                   'mask': str(mask_path.relative_to(ROOT)), 'mask_sha256': sha(mask_path),
                   'mask_method': 'grayscale < 128, discard connected ink components smaller than 8 pixels'},
        'fonts_before': font_facts, 'ids_search': {'queries': needles, 'sources': ids},
        'shape_search': {'counts': {k: v['count'] for k, v in search.items()},
                         'reviewed': 'Top 48 of each small font via figures/e715/font-candidates.png.',
                         'result': 'No matching target found',
                         'limitation': 'Candidate ranking plus finite visual review; not manual examination of every glyph or proof of global Unicode absence.'},
        'calibration': 'chamfer-calibration.json: composition 4.088 is the best of every control; station form 5.637, headword 㑎 4.659, wrong-left 惱 4.394; gate 4.25.',
        'allocation': {'cp': 'E715', 'note': 'E701, E704-E714 occupied; E702/E703 reserved historical slots; E715 absent from all four cmap tables.'},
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
        rebuilt = make_recipe(after)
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
        for label in ('donor-hash-344E', 'donor-hash-60F1', 'frozen-outline'):
            bad = copy.deepcopy(recipe)
            if label == 'donor-hash-344E':
                bad['donor_glyph_sha256']['344E'] = '0'*64
            elif label == 'donor-hash-60F1':
                bad['donor_glyph_sha256']['60F1'] = '0'*64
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
        assert current['sha256'] == old['sha256'] and not current['contains_E715']
        others.append(current)
    registry = json.loads((ROOT/'apps/guji-preview-grid/src/pua-registry.json').read_text())
    entry = next(g for g in registry['glyphs'] if g['cp'] == 'E715')
    for g in registry['glyphs']:
        if str(FONT0.relative_to(ROOT)) in g['fonts']:
            assert g['sha256_after'][FONT0.name] == sha(FONT0)
    left, right = recipe['components']
    gap = right['bounds'][0]-left['bounds'][2]
    assert gap >= recipe['verification']['min_component_gap_units']
    result = {'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
              'operation': entry['history'][-1], 'final_font': facts(FONT0), 'final_glyph': glyph_result,
              'preserved_glyphs': baseline['glyph_order'], 'all_previous_glyphs_and_metrics_unchanged': True,
              'other_fonts': others, 'complete_donor_contours': True,
              'component_gap_units': gap,
              'non_overlap': 'Disjoint x bounds with at least 17 units of gap; both donors internal to plane0.',
              'rebuild_matches_production': True, 'corruption_rejected': rejected,
              'registry_shared_hashes_match': True, 'rollback': audit['rollback']}
    record_path = OUT/'patch-verification.json'
    if record_path.exists():
        commits = json.loads(record_path.read_text()).get('git_commits')
        if commits:
            result['git_commits'] = commits
    write(record_path, result)
    old = (LOCAL/'0452.gj.before').read_text()
    new = ANNOTATION.read_text()
    assert old.count(OLD) == 1
    assert new == old.replace(OLD, NEW)
    write(OUT/'annotation.json', {'checked_at': result['checked_at'],
                                  'page': 452, 'path': str(ANNOTATION.relative_to(ROOT)),
                                  'sha256_before': audit['annotation_before']['sha256'], 'sha256_after': sha(ANNOTATION),
                                  'old': OLD, 'old_codepoints': [f'U+{ord(c):04X}' for c in OLD],
                                  'new': 'U+E715', 'replacements': 1,
                                  'E715_count': new.count(NEW), 'other_text_unchanged': True,
                                  'station_wrong_char_remaining': new.count(chr(STATION_WRONG)),
                                  'git_scope': 'One local edit on the tracked draft page; left for the proofreading batch, not included in the font commit.'})
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    args = parser.parse_args()
    capture() if args.capture else verify()
