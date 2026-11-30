#!/usr/bin/env python3
"""Capture the E718 baseline or verify its recorded insertion and donor recipe.

Left-right composition with one internal donor (䩿, plane0) and one external one
(𩫬, plane2). The station paragraph and the draft write the form as the two real
characters 革鼻 in angle brackets; the woodblock of @713 prints one glyph under
欛 in the 𠥖 entry, a small character tall and two small columns wide. First
replenishment under spec v2: the same-form search (docs/font-replenishment-spec.md
§3.1) ran at both checkpoints and found nothing.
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
from fontTools.misc.transform import Transform
from fontTools.ttLib import TTFont

from guji_ge_bi_components import (ROOT, FONT0, FONT2, RECIPE, SCAN, MASK, CP, MIN_PART_GAP, build, make_recipe,
                                   _distance, pieces)
from guji_pua_patch import build_compose, verify_addition
from guji_songti_components import moved

OUT = ROOT/'docs/research/evidence/e718'
LOCAL = ROOT/'var/font-audit/0713-e718'
ANNOTATION = ROOT/'datasets/kangxi-gold/annotations/0713.gj'
PAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0713.jpg')
CRAWL_DB = ROOT/'var/crawl/kangxi-crawl.sqlite3'
# The station's and the draft's form: two real characters in angle brackets.
OLD = '〈革鼻〉'
NEW = chr(CP)
OCCURRENCES = 1
# Raw page 0713, read off the ink rows: the glyph under 欛 spans the two small
# columns, its 革 in x 955-976 and its 鼻 in x 977-998.
CELLS = {
    'target_whole': [955, 1273, 999, 1325],
    'target_bi_half': [977, 1273, 999, 1324],
    'target_ge_half': [955, 1276, 977, 1321],
    '欛_the_cell_above': [977, 1216, 1000, 1264],
}
MATCH = {'scale': 0.49, 'row_col': [1274, 956], 'ncc': 0.919, 'scale_range_tried': [0.40, 0.60]}
# What the review made of every listed candidate. plane0 and plane2 code points get
# their IDS from the local CHISE snapshot; planef has none, so those are eye readings.
PLANEF_NOTES = {
    'U+F103F': '实心符号（冠形）', 'U+F4CB5': '篆体，左似革、右为曲笔（目测）', 'U+F503B': '篆体（目测）',
    'U+F451E': '篆体（目测）', 'U+F55FA': '篆体（目测）', 'U+F2CF3': '实心符号', 'U+F5966': '实心圆内问号（符号）',
    'U+F1417': '粗线符号', 'U+F0E4A': '粗线符号',
    'U+F1B98': '⿰革員（目测；放大核对：右旁是口、目、八）',
    'U+F7D07': '⿰車責（目测）', 'U+F0754': '⿰多賓一类（目测）', 'U+F5F14': '⿰革亠口冖目乚一类（目测）',
    'U+F85D7': '⿰革音一类（目测）', 'U+F5FF1': '⿰革乞一类（目测）', 'U+F8656': '⿰革夐一类（目测）',
    'U+F61CD': '⿰革責一类（目测）', 'U+F78D1': '⿰革世一类（目测）', 'U+F7AB2': '⿰革專（目测）',
    'U+F7DC8': '⿰革酋一类（目测）', 'U+F2694': '⿰革翁（目测）', 'U+F5E94': '⿰革鳥（目测）',
    'U+F28FF': '⿰革莱一类（目测）', 'U+F2B05': '⿰革容（目测）', 'U+F7E8C': '⿰革番（目测）',
    'U+F7B49': '⿰革守一类（目测）', 'U+F2A01': '⿰革舟（目测）', 'U+F12EA': '⿰革害一类（目测）',
    'U+F776F': '⿰革索（目测）', 'U+F6115': '⿰革豈一类（目测）', 'U+F1F23': '⿰革肱一类（目测）',
    'U+F7B55': '⿰車書一类（目测）', 'U+F1446': '⿰車癡一类（目测）', 'U+F6FAD': '⿰革韙一类（目测）',
    'U+F81CF': '⿰革英（目测）', 'U+F7AE4': '⿰車䜣一类（目测）', 'U+F2041': '⿰車遽一类（目测）',
    'U+F7030': '⿰車春（目测）', 'U+F23C6': '⿰革車（目测）', 'U+F7DBC': '⿰革葺一类（目测）',
    'U+F65C2': '⿰車專（目测）', 'U+F0D31': '⿰革苟一类（目测）', 'U+F1B6B': '⿰車葛（目测）',
    'U+F2B0B': '⿰革篤（目测）', 'U+F5F65': '⿰革忽一类（目测）', 'U+F1F7E': '⿰車星（目测）',
    'U+F5D21': '⿰夲鼻一类（目测：右旁是鼻，左旁不是革）', 'U+F800A': '⿰昜鼻（目测：右旁是鼻，左旁不是革）',
    'U+F6743': '⿰石鼻（目测：右旁是鼻，左旁不是革）',
}
RIGHT_BI = {'U+4D8F', 'U+2A5A4', 'U+2A5AA', 'U+F800A', 'U+F5D21', 'U+F6743'}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')


def facts(path):
    with TTFont(path, recalcTimestamp=False) as font:
        cmap = font.getBestCmap()
        return {
            'path': str(path.relative_to(ROOT)), 'sha256': sha(path),
            'bytes': path.stat().st_size, 'cmap': len(cmap),
            'glyph_order': len(font.getGlyphOrder()),
            'contains_E718': CP in cmap,
            'unmapped_count': len(set(font.getGlyphOrder())-set(cmap.values())),
            'format14': any(t.format == 14 for t in font['cmap'].tables),
            'gsub_features': ([r.FeatureTag for r in font['GSUB'].table.FeatureList.FeatureRecord]
                              if 'GSUB' in font else []),
        }


def ids_index():
    index = {}
    for path in (ROOT/'var/font-audit/0373/babelstone-ids.txt', ROOT/'var/font-audit/0367/cjkvi-ids.txt'):
        for line in path.read_text(encoding='utf-8').splitlines():
            if line.startswith('U+'):
                head, _char, ids = line.split('\t')[:3]
                index.setdefault(int(head[2:], 16), []).append(ids.lstrip('^').split('$')[0])
    return index


def site_record():
    db = sqlite3.connect(CRAWL_DB)
    out = []
    for code in (0x20956,):            # the crawl stores codepoint as a decimal string
        row = db.execute('SELECT record_json FROM entries WHERE codepoint=?', (str(code),)).fetchone()
        if row is None:
            out.append({'codepoint': f'U+{code:04X}', 'present': False})
            continue
        rec = json.loads(row[0])
        places = []
        for i, para in enumerate(rec['text_paragraphs']):
            j = para.find(OLD)
            if j >= 0:
                ctx = para[max(0, j-6):j+len(OLD)+2]
                places.append({'paragraph': i, 'context': ctx, 'context_codepoints': [f'U+{ord(c):04X}' for c in ctx]})
        out.append({'codepoint': f'U+{code:04X}', 'unicode': rec['unicode'], 'sword': rec['sword'],
                    'radical': rec['radical'], 'total_strokes': rec['total_strokes'], 'pua_other': rec['pua_other'],
                    'tongwen_edition': rec.get('tongwen_edition'), 'wuying_edition': rec.get('wuying_edition'),
                    'text_paragraphs': rec['text_paragraphs'], 'descriptive_form': places})
    db.close()
    return out


def reviewed(name, ids):
    """The candidates of one sweep file with what the review made of each."""
    data = json.loads((OUT/name).read_text())
    out = []
    for font in data['fonts']:
        for query, rows in font['top'].items():
            for row in rows:
                cp = row['cp']
                note = PLANEF_NOTES.get(cp)
                if note is None:
                    note = '／'.join(dict.fromkeys(ids.get(int(cp[2:], 16), [])))
                    if note is None:
                        raise ValueError(f'No IDS and no reading for {cp}')
                out.append({'font': font['font'], 'query': query, 'cp': cp, 'score': row['score'],
                            'ids_or_reading': note, 'same_form': False,
                            'class': 'right side is 鼻, left side is not 革' if cp in RIGHT_BI else None})
    return {'file': f'docs/research/evidence/e718/{name}', 'tool_sha256': data['tool_sha256'],
            'generated_at': data['generated_at'], 'queries': [{'name': q['name'], 'ink_box': q['ink_box']} for q in data['queries']],
            'fonts': [{'font': f['font'], 'sha256': f['sha256'], 'swept': f['swept'], 'blank': f['blank']} for f in data['fonts']],
            'review_sheets': len(data['review_sheets']), 'candidates': out}


def capture():
    if (OUT/'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    OUT.mkdir(parents=True, exist_ok=True)
    LOCAL.mkdir(parents=True, exist_ok=True)
    mask_path = ROOT/'tools/fonts/sources/e718-scan-mask.png'
    shutil.copy2(ANNOTATION, LOCAL/'0713.gj.before')
    font_facts = [facts(ROOT/'apps/guji-preview-grid/public/fonts'/name) for name in
                  ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')]
    assert not any(f['contains_E718'] for f in font_facts)
    ids = ids_index()
    donors = {f'U+{cp:04X}': sorted(set(v)) for cp, v in ids.items() if cp in (0x4A7F, 0x29AEC, 0x20956, 0x4D8F, 0x5B36, 0x2A5A4, 0x4A87)}
    ids_facts = {
        'sources': [str(p.relative_to(ROOT)) for p in (ROOT/'var/font-audit/0373/babelstone-ids.txt', ROOT/'var/font-audit/0367/cjkvi-ids.txt')],
        'target_matches': [f'U+{cp:04X} {s}' for cp, v in ids.items() for s in v if '⿰革鼻' in s or '⿰鼻革' in s],
        'ids_with_革_and_鼻': [f'U+{cp:04X} {s}' for cp, v in ids.items() for s in v if '革' in s and '鼻' in s],
        'right_side_鼻': sorted({f'U+{cp:04X} {s}' for cp, v in ids.items() for s in v if s.startswith('⿰') and s.endswith('鼻') and len(s) <= 5}),
        'donors_and_near_neighbours': donors,
    }
    irg = json.loads((OUT/'irg-lookup.json').read_text())
    cal = json.loads((OUT/'chamfer-calibration.json').read_text())
    sweeps = {'checkpoint_A': reviewed('shape-sweep-A.json', ids),
              'checkpoint_B': reviewed('shape-sweep-B.json', ids),
              'checkpoint_B_planef_deepened': reviewed('shape-sweep-B-planef40.json', ids)}
    for s in sweeps.values():
        s['reviewed'] = 'every listed candidate looked at on its review sheet (long side 380 px) and described part by part'
        s['result'] = '未发现同形字'
    draft = ANNOTATION.read_text()
    tracked = subprocess.run(['git', 'ls-files', '--error-unmatch', str(ANNOTATION.relative_to(ROOT))],
                             cwd=ROOT, capture_output=True).returncode == 0
    write(OUT/'audit.json', {
        'captured_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'page': 713, 'headword': '𠥖', 'headword_codepoint': 'U+20956',
        'context': draft[draft.find('#𠥖'):draft.find('刀。', draft.find('#𠥖'))+2] if '#𠥖' in draft else draft,
        'target_ids': '⿰革鼻',
        'unicode_status': 'independent-codepoint-not-confirmed',
        'transcription': {
            'station_and_draft': '〈革鼻〉 — two real characters 革 U+9769 鼻 U+9F3B inside angle brackets U+3008 U+3009',
            'woodblock': 'One glyph under 欛 in the left half of the entry: rows 1273-1324, x 955-998 (44x52 px on the raw page), its 革 in x 955-976 and its 鼻 in x 977-998, one small column each; a small character beside it (欛) is 23x48',
            'raw_page': {'path': str(PAGE), 'sha256': sha(PAGE), 'cells_xyxy': CELLS, 'template_match': MATCH,
                         'note': 'a first search over scales 0.26-0.40 had picked the cell of 欛, which is one small column wide; the target is two'},
            'ctext': {'url': 'https://ctext.org/dictionary.pl?if=gb&char=%F0%A0%A5%96', 'retrieved': '2026-11-26',
                      'response_sha256': '8649289c977c21eeeebf4ae25bd0ff6439b0f7f46ab26ae80bbf0ea5b8a42c9c',
                      'text': '《康熙字典·匚部·十一》𠥖：《集韻》大計切，音弟。刀鞞。《篇海》刀欛〈革鼻〉刀。',
                      'kaozheng_note': 'none on the page (no 謹按, no 考證)'},
        },
        'distinction': 'No encoded character has IDS ⿰革鼻 in the local CHISE snapshot (Basic + Ext-B), and none has both 革 and 鼻 in any arrangement. ⿰X鼻 has 25 encoded members (䶏 ⿰弟鼻, 嬶 ⿰女鼻, 𪖤 ⿰危鼻, 𩫬 ⿰高鼻, ...) and none of their left sides is 革; the ⿰革X members pair 革 with another right side (䩿 ⿰革賁, 䪇 ⿰革蒪, ...).',
        'near_neighbours': [
            {'char': '䶏', 'cp': 'U+4D8F', 'ids': '⿰弟鼻', 'why_not_target': '弟 on the left', 'patcher_metric_score': cal['scores']['䶏-⿰弟鼻']},
            {'char': '𪖤', 'cp': 'U+2A5A4', 'ids': '⿰危鼻', 'why_not_target': '危 on the left', 'patcher_metric_score': cal['scores']['𪖤-⿰危鼻']},
            {'char': '䪇', 'cp': 'U+4A87', 'ids': '⿰革蒪', 'why_not_target': '蒪 on the right', 'composition_query_rank': 1},
        ],
        'site_record': site_record(),
        'source': {'screenshot': str(SCAN.relative_to(ROOT)), 'screenshot_sha256': sha(SCAN),
                   'screenshot_note': 'User-provided site-zoom crop of the woodblock (paper and ink visible), 120x128 px, ink box 87x102.',
                   'mask': str(mask_path.relative_to(ROOT)), 'mask_sha256': sha(mask_path),
                   'mask_method': 'grayscale < 128, discard connected ink components smaller than 8 pixels (none dropped)'},
        'fonts_before': font_facts,
        'ids_search': {'queries': ['⿰革鼻', '革 and 鼻'], **ids_facts},
        'shape_search': {'spec': 'docs/font-replenishment-spec.md §3.1 (v2)', 'tool': 'tools/fonts/guji_font_sweep.py',
                         'ruler': 'guji_pua_patch.norm_ink + chamfer, every mapped code point from U+2E80 up',
                         'planef_reviewed': 'checkpoint A: top 5 of each of three queries; checkpoint B: top 40 with the first rough composition',
                         'plane0_plane2_reviewed': 'checkpoint B: top 20 each',
                         'limitation': 'Ranking plus review of the listed candidates; not proof that no same-form glyph exists anywhere, and unmapped glyphs, GSUB and format-14 alternates are not swept.',
                         **sweeps},
        'irg_lookup': {'database': 'IRG WS2024', 'page_version': irg['control']['page_version'],
                       'queries': list(irg['queries']), 'result': 'Record Not Found for all three; control ⿱丷丁 returns 00035',
                       'evidence': 'docs/research/evidence/e718/irg-lookup.json'},
        'calibration': {'gate': cal['gate'], 'scores': cal['scores'], 'role': 'regression tripwire, not a target',
                        'decision': cal['decision'], 'evidence': 'docs/research/evidence/e718/chamfer-calibration.json'},
        'user_rule': '2026-11-26：不应该追求与截图字形绝对相似，而是应该与小字字体的风格保持一致。So both halves keep their native size; the variant with the 革 squeezed to the woodblock margins scores closer to the scan and is recorded, not adopted.',
        'allocation': {'cp': 'E718', 'note': 'E701, E704-E717 occupied; E702/E703 reserved historical slots; E718 absent from all four cmap tables.'},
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
        for label in ('donor-hash-4A7F', 'donor-hash-29AEC', 'frozen-outline'):
            bad = copy.deepcopy(recipe)
            if label == 'donor-hash-4A7F':
                bad['donor_glyph_sha256']['4A7F'] = '0'*64
            elif label == 'donor-hash-29AEC':
                bad['external_donors'][0]['glyph_sha256']['29AEC'] = '0'*64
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
        # The two halves rebuilt from the frozen transforms, measured against each other.
        with TTFont(FONT2, recalcTimestamp=False) as donor:
            ge, bi = pieces(after, donor)
        left, right = recipe['components']
        gap = _distance(moved(ge, Transform(*left['transform'])), moved(bi, Transform(*right['transform'])))
        ver = recipe['verification']
        if not MIN_PART_GAP <= gap or abs(gap - ver['horizontal_break_units']) > 0.5:
            raise ValueError(f'Component distance {gap:.2f} is not the frozen break')
    others = []
    for old in audit['fonts_before'][1:]:
        current = facts(repo_path(old['path']))
        assert current['sha256'] == old['sha256'] and not current['contains_E718']
        others.append(current)
    registry = json.loads((ROOT/'apps/guji-preview-grid/src/pua-registry.json').read_text())
    entry = next(g for g in registry['glyphs'] if g['cp'] == 'E718')
    for g in registry['glyphs']:
        if str(FONT0.relative_to(ROOT)) in g['fonts']:
            assert g['sha256_after'][FONT0.name] == sha(FONT0)
    left, right = recipe['components']
    result = {'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
              'operation': entry['history'][-1], 'final_font': facts(FONT0), 'final_glyph': glyph_result,
              'preserved_glyphs': baseline['glyph_order'], 'all_previous_glyphs_and_metrics_unchanged': True,
              'other_fonts': others, 'complete_donor_contours': True,
              'component_distance_units': round(gap, 2),
              'component_boxes': {'left_革': [round(v, 2) for v in left['bounds']], 'right_鼻': [round(v, 2) for v in right['bounds']]},
              'scales': {'common': [round(left['transform'][0], 4), round(left['transform'][3], 4)],
                         'bi_shift_native_units': ver['bi_shift_units_native']},
              'structure': 'Left-right composition at native sizes. The 革 horizontal and the 丌 bar are collinear (the donors put them in the same rows) and one stroke height apart; everywhere else the halves are farther apart than that. The boxes overlap in x because the 丌 bar is wide, which is ink-free.',
              'rebuild_matches_production': True, 'corruption_rejected': rejected,
              'registry_shared_hashes_match': True, 'rollback': audit['rollback']}
    record_path = OUT/'patch-verification.json'
    if record_path.exists():
        commits = json.loads(record_path.read_text()).get('git_commits')
        if commits:
            result['git_commits'] = commits
    write(record_path, result)
    old = (LOCAL/'0713.gj.before').read_text()
    new = ANNOTATION.read_text()
    assert old.count(OLD) == OCCURRENCES
    assert new == old.replace(OLD, NEW)
    write(OUT/'annotation.json', {'checked_at': result['checked_at'],
                                  'page': 713, 'path': str(ANNOTATION.relative_to(ROOT)),
                                  'sha256_before': audit['annotation_before']['sha256'], 'sha256_after': sha(ANNOTATION),
                                  'old': OLD, 'old_codepoints': [f'U+{ord(c):04X}' for c in OLD],
                                  'new': 'U+E718', 'replacements': OCCURRENCES,
                                  'where': ['text: 【篇海】刀欛〈革鼻〉刀'],
                                  'E718_count': new.count(NEW), 'other_text_unchanged': True,
                                  'station_form_remaining': new.count(OLD),
                                  'git_scope': 'One local edit on the untracked draft page; left for the proofreading batch, not included in the font commit.'})
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    args = parser.parse_args()
    capture() if args.capture else verify()
