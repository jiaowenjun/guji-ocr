#!/usr/bin/env python3
"""Capture the E717 baseline or verify its recorded insertion and donor recipe.

Second top-bottom composition of the series. The station paragraph and the draft
write the form as two real characters 共巾; the woodblock prints one glyph cell,
共 over 巾, both in the text and in the commentary of @602.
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

from guji_gong_jin_components import ROOT, FONT0, RECIPE, SCAN, FIGURES, CP, build, make_recipe
from guji_pua_patch import build_compose, verify_addition

OUT = ROOT/'docs/research/evidence/e717'
LOCAL = ROOT/'var/font-audit/0602-e717'
ANNOTATION = ROOT/'datasets/kangxi-gold/annotations/0602.gj'
PAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0602.jpg')
CRAWL_DB = ROOT/'var/crawl/kangxi-crawl.sqlite3'
# The station's and the draft's form: two real characters, spelled from code points on purpose.
OLD = ''.join(chr(int(h, 16)) for h in ['5171', '5DFE'])
NEW = chr(CP)
# One glyph in the text, one in the commentary.
OCCURRENCES = 2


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
            'contains_E717': CP in cmap,
            'unmapped_count': len(set(font.getGlyphOrder())-set(cmap.values())),
            'format14': any(t.format == 14 for t in font['cmap'].tables),
            'gsub_features': ([r.FeatureTag for r in font['GSUB'].table.FeatureList.FeatureRecord]
                              if 'GSUB' in font else []),
        }


def site_paragraphs():
    """The station's own records carry the two-character form; kept verbatim as
    the divergence evidence."""
    db = sqlite3.connect(CRAWL_DB)
    out = []
    for code in (0x51AA, 0x5E42):
        row = db.execute('SELECT record_json FROM entries WHERE codepoint=?', (code,)).fetchone()
        if row is None:
            out.append({'codepoint': f'U+{code:04X}', 'present': False})
            continue
        rec = json.loads(row[0])
        places = []
        for i, para in enumerate(rec['text_paragraphs']):
            start = 0
            while True:
                j = para.find(OLD, start)
                if j < 0:
                    break
                ctx = para[max(0, j-7):j+7]
                places.append({'paragraph': i, 'context': ctx,
                               'context_codepoints': [f'U+{ord(c):04X}' for c in ctx]})
                start = j + len(OLD)
        out.append({'codepoint': f'U+{code:04X}', 'unicode': rec['unicode'], 'sword': rec['sword'],
                    'pua_other': rec['pua_other'], 'two_character_form': places})
    db.close()
    return out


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
    mask_path = ROOT/'tools/fonts/sources/e717-scan-mask.png'
    context = Image.open(SCAN).convert('RGB')
    ImageDraw.Draw(context).rectangle((12, 3, 139, 121), outline='#c43b32', width=2)
    context.resize((438, 366)).save(FIGURES/'page-context.png')
    shutil.copy2(ANNOTATION, LOCAL/'0602.gj.before')
    font_facts = [facts(ROOT/'apps/guji-preview-grid/public/fonts'/name) for name in
                  ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')]
    assert not any(f['contains_E717'] for f in font_facts)
    ids_sources = sorted((ROOT/'var/font-audit/0373/ids').glob('IDS*.txt')) + [
        ROOT/'var/font-audit/0373/babelstone-ids.txt', ROOT/'var/font-audit/0367/cjkvi-ids.txt']
    ids = []
    for path in ids_sources:
        lines = [s for s in path.read_text().splitlines() if s.startswith(('U+', 'U-'))]
        ids.append({'path': str(path.relative_to(ROOT)), 'sha256': sha(path), 'entries': len(lines),
                    'target_matches': [s for s in lines if '⿱共巾' in s],
                    # Component-based exhaust: every IDS that has 共 and 巾, or 共 on top.
                    'ids_with_共_and_巾': [s for s in lines if '共' in s and '巾' in s],
                    'ids_on_top_共': [s for s in lines if '⿱共' in s],
                    'donor_entries': [s for s in lines if s.startswith(('U+86EC', 'U+5E23'))]})
    search = json.loads((OUT/'font-search.json').read_text())
    sweep = json.loads((OUT/'full-sweep.json').read_text())
    irg = json.loads((OUT/'irg-lookup.json').read_text())
    draft = ANNOTATION.read_text()
    tracked = subprocess.run(['git', 'ls-files', '--error-unmatch', str(ANNOTATION.relative_to(ROOT))],
                             cwd=ROOT, capture_output=True).returncode == 0
    write(OUT/'audit.json', {
        'captured_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'page': 602, 'headword': '冪', 'headword_codepoint': 'U+51AA',
        'context': draft[draft.find('【周禮'):draft.find('物。')+2] if '【周禮' in draft else draft,
        'target_ids': '⿱共巾',
        'unicode_status': 'independent-codepoint-not-confirmed',
        'unihan_identity': {'station_char_共_U+5171': unihan_lines(0x5171),
                            'station_char_巾_U+5DFE': unihan_lines(0x5DFE)},
        'transcription_divergence': {
            'station_and_draft': '共巾 — two real characters 共 U+5171 巾 U+5DFE, no brackets',
            'woodblock': 'One glyph cell, 共 over 巾, in the text (冪人掌⿱共巾冪) and again in the commentary (⿱共巾可以覆物)',
            'corroboration': [
                'The user supplied the woodblock crop of a single glyph and named the IDS ⿱共巾.',
                'Raw page 0602: the crop matches the text occurrence at rows 1199-1247, x 493-546 (128-grid chamfer 0.225) and not the commentary one at rows 1381-1428 (2.761); both are single cells between 掌/冪 and 註/可.',
                'CHISE 蛬 U+86EC = ⿱共虫 and 帣 U+5E23 = ⿱龹巾, so 蛬\'s top half is the 共 and 帣\'s bottom half the 巾 the user named as donors.',
            ],
            'limitation': 'The two woodblock occurrences differ slightly in layout (the text one has the narrower 龷); the crop is the text one and is the only scan evidence used for scoring.',
        },
        'distinction': 'No encoded character has IDS ⿱共巾 in the local CHISE snapshot (Basic + Ext-B). ⿱共X entries pair 共 with another component: 𢀼 ⿱共巴, 𢁀 ⿱共包, 𢙄 ⿱共心, 巷 ⿱共巳, 恭 ⿱共⺗, 拲 ⿱共手, 蛬 ⿱共虫, 輂 ⿱共車, 㭟 ⿱共朩, 㳟 ⿱共氺, 𤱺 ⿱共田, U+25187 ⿱共目, U+2E20D ⿱共糸. The only IDS with both 共 and 巾 is the left-right 𢂔 U+22094 ⿰巾共.',
        'near_neighbor': {'char': '㭟', 'cp': 'U+3B5F', 'ids': '⿱共朩',
                          'why_not_target': '木/朩 below instead of 巾',
                          'patcher_metric_score': 2.468, 'composition_score': 2.150},
        'lookalikes': [
            {'char': '𢎵', 'cp': 'U+223B5', 'font': 'guji-plane2.ttf', 'ids': '⿻弗丨',
             'why_not_target': '弗 plus a vertical; no 八 strokes', 'patcher_metric_score': 2.639},
            {'char': '𤱺', 'cp': 'U+24C7A', 'font': 'guji-plane2.ttf', 'ids': '⿱共田',
             'why_not_target': '田 below instead of 巾', 'sweep_distance': 1.208},
        ],
        'site_record': site_paragraphs(),
        'source': {'page_path': str(PAGE), 'page_sha256': sha(PAGE),
                   'screenshot': str(SCAN.relative_to(ROOT)), 'screenshot_sha256': sha(SCAN),
                   'screenshot_note': 'User-provided site-zoom crop (crisp) of the text occurrence; archived per the E708/E710-E716 precedent.',
                   'mask': str(mask_path.relative_to(ROOT)), 'mask_sha256': sha(mask_path),
                   'mask_method': 'grayscale < 128, discard connected ink components smaller than 8 pixels'},
        'fonts_before': font_facts, 'ids_search': {'queries': ['⿱共巾'], 'sources': ids},
        'shape_search': {'counts': {k: v['count'] for k, v in search.items()},
                         'reviewed': 'Top 16 of each small font via figures/e717/font-candidates.png and the top 100 rescoped with the patcher metric via figures/e717/font-candidates-rescored.png.',
                         'result': 'No matching target found',
                         'limitation': 'Candidate ranking plus finite visual review; not manual examination of every glyph or proof of global Unicode absence.'},
        'full_sweep': {'swept': {k: v['glyphs_compared'] for k, v in sweep['swept'].items()},
                       'reviewed': 'figures/e717/full-sweep-candidates.png (leading 12 of each font); planef leaders re-rendered at 360-420 px against 巾, 寸 and 帣.',
                       'result': sweep['conclusion'], 'limitation': sweep['limitation'],
                       'evidence': 'docs/research/evidence/e717/full-sweep.json'},
        'irg_lookup': {'database': 'IRG WS2024', 'page_version': irg['page_version'],
                       'queries': list(irg['queries']), 'result': 'Record Not Found for all three queries; control ⿱丷丁 returns 00035',
                       'evidence': 'docs/research/evidence/e717/irg-lookup.json'},
        'calibration': 'chamfer-calibration.json: composition 2.150 is the best of every control; nearest are 恭 2.785, 蛬 2.880, the donors composed at their native positions 3.050, 帣 with the wrong top 3.227, 巷 3.343, headword 冪 3.724, standalone 巾 5.042, bottom-only 5.442, standalone 共 5.923, top-only 5.997; gate 2.4.',
        'allocation': {'cp': 'E717', 'note': 'E701, E704-E716 occupied; E702/E703 reserved historical slots; E717 absent from all four cmap tables.'},
        'annotation_before': {'path': str(ANNOTATION.relative_to(ROOT)), 'sha256': sha(ANNOTATION),
                              'tracked': tracked, 'target_occurrences': draft.count(OLD)},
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
        for label in ('donor-hash-86EC', 'donor-hash-5E23', 'frozen-outline'):
            bad = copy.deepcopy(recipe)
            if label == 'donor-hash-86EC':
                bad['donor_glyph_sha256']['86EC'] = '0'*64
            elif label == 'donor-hash-5E23':
                bad['donor_glyph_sha256']['5E23'] = '0'*64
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
        assert current['sha256'] == old['sha256'] and not current['contains_E717']
        others.append(current)
    registry = json.loads((ROOT/'apps/guji-preview-grid/src/pua-registry.json').read_text())
    entry = next(g for g in registry['glyphs'] if g['cp'] == 'E717')
    for g in registry['glyphs']:
        if str(FONT0.relative_to(ROOT)) in g['fonts']:
            assert g['sha256_after'][FONT0.name] == sha(FONT0)
    ver = recipe['verification']
    for key in ('measured_vertical_clearance_units', 'measured_min_part_distance_units'):
        assert ver['min_part_gap_units'] <= ver[key] <= ver['max_part_gap_units'], key
    top, bottom = recipe['components']
    assert min(top['bounds'][2], bottom['bounds'][2]) > max(top['bounds'][0], bottom['bounds'][0])
    result = {'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
              'operation': entry['history'][-1], 'final_font': facts(FONT0), 'final_glyph': glyph_result,
              'preserved_glyphs': baseline['glyph_order'], 'all_previous_glyphs_and_metrics_unchanged': True,
              'other_fonts': others, 'complete_donor_contours': True,
              'part_gap_units': {'centre_vertical_to_horizontal': ver['measured_vertical_clearance_units'],
                                 'minimum_anywhere': ver['measured_min_part_distance_units'],
                                 'donor_蛬_reference': ver['donor_reference_clearance_units'],
                                 'gate': [ver['min_part_gap_units'], ver['max_part_gap_units']]},
              'structure': 'Top-bottom composition: the 共 stays strictly separated from the 巾 everywhere and the 巾\'s centre vertical sits at the long horizontal, within the tolerance around the clearance 蛬 itself keeps; no separation gate applies as in left-right cases.',
              'rebuild_matches_production': True, 'corruption_rejected': rejected,
              'registry_shared_hashes_match': True, 'rollback': audit['rollback']}
    record_path = OUT/'patch-verification.json'
    if record_path.exists():
        commits = json.loads(record_path.read_text()).get('git_commits')
        if commits:
            result['git_commits'] = commits
    write(record_path, result)
    old = (LOCAL/'0602.gj.before').read_text()
    new = ANNOTATION.read_text()
    assert old.count(OLD) == OCCURRENCES
    assert new == old.replace(OLD, NEW)
    write(OUT/'annotation.json', {'checked_at': result['checked_at'],
                                  'page': 602, 'path': str(ANNOTATION.relative_to(ROOT)),
                                  'sha256_before': audit['annotation_before']['sha256'], 'sha256_after': sha(ANNOTATION),
                                  'old': OLD, 'old_codepoints': [f'U+{ord(c):04X}' for c in OLD],
                                  'new': 'U+E717', 'replacements': OCCURRENCES,
                                  'where': ['text: 冪人掌⿱共巾冪', 'commentary: 【註】⿱共巾可以覆物'],
                                  'E717_count': new.count(NEW), 'other_text_unchanged': True,
                                  'station_two_char_form_remaining': new.count(OLD),
                                  'git_scope': 'Two local edits on the untracked draft page; left for the proofreading batch, not included in the font commit.'})
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    args = parser.parse_args()
    capture() if args.capture else verify()
