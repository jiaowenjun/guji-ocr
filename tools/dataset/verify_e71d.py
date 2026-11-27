#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Capture the baseline or verify the recorded insertion of U+E71D ⿱⿱⺊禸⿱⺊禸.

--capture writes audit.json before anything is written; verify() runs after the glyph is in
the font and checks it against the font, the frozen recipe, the registry and the evidence.
It refuses to overwrite the audit.

The form the woodblock of @734 prints under 作 in the 𠨁 entry (「【字林】與禼同。蟲名。又人名.
又作X〈㔽下木〉。」). The station and ctext print it as the description 〈𠧚下禸〉, which the
user rejected: it is two ⿱⺊禸, one above the other, the upper one smaller, built after 𥜽.
The same-form search of spec v2 (docs/font-replenishment-spec.md §3.1) ran at both
checkpoints and found nothing.

Besides the usual checks verify() compares the ink of the glyph with the ink of its four
parts rendered alone: every pixel of every part has to be in the glyph, and each part has to
be missed when it is left out."""
import argparse
import copy
import hashlib
import json
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fontTools.misc.transform import Transform
from fontTools.ttLib import TTFont

from guji_double_bu_rou_components import (ROOT, FONT0, FONT2, CP, IDS, VERSION, MIN_UNIT_GAP, REF_CHAR, REF_CP, REF_IDS, SI_CHAR, SI_CP,
                                           build, frozen_hashes, make_recipe, pieces, verify_donors)
from guji_pua_patch import build_compose, verify_addition
from guji_songti_components import bbox, contours
from verify_e71c import ids_index, sha, write
from verify_e71a_e71b import part_probe

OUT = ROOT / 'docs/research/evidence/e71d'
ANNOTATION = ROOT / 'kangxi-gold/annotations/0734.gj'
CRAWL_DB = ROOT / 'var/crawl/kangxi-crawl.sqlite3'
RECIPE = ROOT / 'tools/dataset/font-sources/e71d-songti-v1.json'
STAMP_TAIL = '-e71c-1-e71d-1'
HEADWORD, HEADWORD_CP = '𠨁', '20A01'
DESCRIPTIVE = '〈𠧚下禸〉'
# What the review made of every planef candidate (no IDS exists there; eye readings on the
# review sheets of the sweep tool), and of the few encoded code points the local IDS snapshot
# does not list.
PLANEF_NOTES = {
    'U+F0A79': '𠨄一族：⺊下方框内存曲笔，下为冂内存口', 'U+F0D21': '篆书（冂内存車形曲笔）', 'U+F0D6A': '𠨄的篆书写法（卤下冂内存乂）',
    'U+F0D7E': '篆书密笔', 'U+F0D93': '曳一类（框内存厶，长捺）', 'U+F109F': '实心篆书（龏一类）',
    'U+F10BB': '实心篆书（冂内人形曲笔）', 'U+F12B8': '𠨄一族：方框内乂，冂内乂', 'U+F141A': '篆书（馬一类）',
    'U+F168C': '篆书密笔（⿰⿱屮田隹一类）', 'U+F18BE': '宀下密笔（寥一类）', 'U+F18ED': '实心篆书（冂内两横：自一类）',
    'U+F2726': '篆书（上文形，下厶）', 'U+F27EC': '篆书实心（也/乚一类曲笔）', 'U+F28AC': '实心篆书（龏一类）',
    'U+F296F': '⺊下一个空方框，再下冂内存撇折——上面的框里没有厶，只有一个⺊', 'U+F2E29': '篆书密笔（⿰⿱屮田隹）', 'U+F3219': '篆书（⺊在冂上，框内車形密笔与两腿）——一个⺊、一层框',
    'U+F321A': '篆书（⺊在冂上，框内寅形密笔与两腿）——一个⺊、一层框', 'U+F3221': '篆书（冂内囱形）', 'U+F3301': '篆书（冂内酉形密笔）',
    'U+F330D': '篆书（左曲笔，右弓形）', 'U+F330F': '篆书（冂内存曲笔与横）', 'U+F3314': '篆书（冂内酉形密笔）',
    'U+F3CA5': '篆书（上父形，下冂内存口）', 'U+F3CAC': '篆书密笔（𨸏一类）', 'U+F3D4D': '篆书（冂内存折笔与小口）',
    'U+F3D51': '篆书（冂内亠形与女）', 'U+F3D59': '篆书（冂内鼏形曲笔）', 'U+F3EC9': '篆书密笔（攀一类）',
    'U+F437A': '篆书（冂内罒形）', 'U+F43B4': '篆书（⺌在上，一个高框内叠着回纹与带厶的匚）——没有两个⺊，篆书', 'U+F463B': '篆书（禮/豐一类密笔）',
    'U+F4732': '篆书（冂内盒形）', 'U+F4738': '篆书（冂内窭形曲笔）', 'U+F473E': '篆书（冂内囱形曲笔）',
    'U+F473F': '篆书（冂内寍形）', 'U+F4741': '篆书密笔（鬲一类）', 'U+F4745': '篆书（冂内网形，下火）',
    'U+F4804': '篆书密笔（羅一类）', 'U+F489C': '篆书密笔（厲一类）', 'U+F49EF': '篆书密笔（萬一类）',
    'U+F49F0': '篆书（上卅形，下带横的框）', 'U+F49FE': '篆书密笔（⿰⿱屮田隹）', 'U+F4CD1': '篆书密笔',
    'U+F5000': '篆书笔意（⺊在冂上，框内回纹与厶形卷曲）——一个⺊、一层框', 'U+F5065': '篆书（⺊在冂上，框内車形与两腿）——一个⺊、一层框', 'U+F5072': '篆书（冂内两道曲笔与叉）',
    'U+F5074': '篆书（冂内存曲笔与小口）', 'U+F507C': '篆书（冂内四道曲笔）', 'U+F508E': '篆书密笔（籬一类）',
    'U+F5235': '篆书密笔（⿰⿱屮田隹）', 'U+F527D': '篆书密笔（薄一类）', 'U+F527E': '篆书密笔（攀一类）',
    'U+F540A': '篆书（冂内寅形曲笔）', 'U+F540E': '篆书（冂内寗形密笔）', 'U+F5415': '篆书密笔（冂内存聯形）',
    'U+F55A5': '篆书密笔（攀一类）', 'U+F55A6': '篆书密笔（攀一类）', 'U+F5613': '篆书（車一类）',
    'U+F5663': '篆书（左弓形曲笔，右皿形）', 'U+F566C': '篆书（冂内存弓形曲笔）', 'U+F575A': '篆书（上点与横，下冂内存口）',
    'U+F5770': '篆书密笔（⿰⿱屮田隹一类）', 'U+F5ADF': '𠨄一族：⺊下方框内存曲笔，下为冂内存口', 'U+F5B2B': '東（实心）',
    'U+F5B6B': '⺊下开口框内存两道弯笔，框腿与左下长撇连成一气——一层框，不是两层⺊禸', 'U+F5C5D': '鼎一类（上目形，下两腿与厶）', 'U+F63E2': '𠨄一族：⺊下带两道横的方框，下为冋',
    'U+F6521': '⿱亼禸一类：人下一横，下冂内存厶——上面是人不是⺊，只有一层', 'U+F7144': '高', 'U+F868A': '書一类',
    # encoded, but not in the IDS snapshot (Siddham signs, printed as dots)
    'U+115C0': '悉达文字符号（nukta）：上下两个圆点', 'U+115BD': '悉达文字符号（anusvara）：上下两个墨点',
    'U+F89C1': '⺊下方框内存車形，下冂内存乚——一个⺊，上面的框里不是厶', 'U+F9131': '鳥/馬一类', 'U+FC572': '篆书（⺷头下皿）',
    'U+FC5C5': '篆书（⺷头下田）', 'U+FC6BA': '实心符号（壶形）', 'U+FC712': '兩一类（冂内两个人形）',
    'U+FC785': '角',
}
# ⺊ over a frame, something else inside or below
SAME_TOP = ['U+F0A79', 'U+F0D6A', 'U+F12B8', 'U+F296F', 'U+F3219', 'U+F321A', 'U+F43B4', 'U+F5000', 'U+F5065', 'U+F5ADF', 'U+F5B6B', 'U+F63E2', 'U+F7144', 'U+F868A', 'U+F89C1']
SWEEPS = [('A', 'shape-sweep-A.json'), ('A deepened', 'shape-sweep-A-deep20.json'),
          ('B', 'shape-sweep-B.json'), ('B planef deepened', 'shape-sweep-B-planef40.json')]
# Ink probe: every pixel of every part must be in the glyph. Rendering at 220 px on an
# alphabetic baseline at (44, 400); ink is darker than 128.
PROBE = {'union_iou_from': 0.995, 'part_pixels_missing_up_to': 0.002, 'part_share_from': 0.03}
PART_KEYS = ('下部框', '下部厶', '上部框', '上部厶')


def facts(path):
    path = Path(path)
    with TTFont(path, recalcTimestamp=False) as font:
        cmap = font.getBestCmap()
        return {'path': str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path), 'sha256': sha(path),
                'bytes': path.stat().st_size, 'cmap': len(cmap), 'glyph_order': len(font.getGlyphOrder()), 'has_E71D': CP in cmap}


def site_record(codepoint):
    db = sqlite3.connect(CRAWL_DB)
    row = db.execute('SELECT record_json FROM entries WHERE codepoint=?', (str(codepoint),)).fetchone()   # a decimal string
    db.close()
    rec = json.loads(row[0])
    return {'codepoint': rec['unicode'], 'pua_other': rec['pua_other'], 'radical': rec.get('radical'),
            'tongwen_edition': rec.get('tongwen_edition'), 'wuying_edition': rec.get('wuying_edition'),
            'text_paragraphs': rec['text_paragraphs']}


def reviewed(ids):
    """The candidates of the sweep files with what the review made of each."""
    out, files = [], []
    for label, fname in SWEEPS:
        data = json.loads((OUT / fname).read_text(encoding='utf-8'))
        for font in data['fonts']:
            for query, rows in font['top'].items():
                for rank, row in enumerate(rows, 1):
                    cp = row['cp']
                    note = PLANEF_NOTES.get(cp)
                    if note is None:
                        note = '／'.join(dict.fromkeys(ids.get(int(cp[2:], 16), [])))
                    if not note:
                        raise ValueError(f'No IDS and no reading for {cp} ({fname})')
                    out.append({'checkpoint': label, 'file': fname, 'font': font['font'], 'query': query, 'rank': rank, 'cp': cp,
                                'score': row['score'], 'ids_or_reading': note, 'same_form': False,
                                'class': '⺊ over a frame, something else inside or below' if cp in SAME_TOP else None})
        files.append({'checkpoint': label, 'file': f'docs/research/evidence/e71d/{fname}', 'tool_sha256': data['tool_sha256'],
                      'generated_at': data['generated_at'],
                      'queries': [{'name': q['name'], 'ink_box': q['ink_box'], 'path': q.get('path'), 'char': q.get('char'), 'font': q.get('font'),
                                   'sha256': q.get('sha256')} for q in data['queries']],
                      'fonts': [{'font': f['font'], 'sha256': f['sha256'], 'swept': f['swept']} for f in data['fonts']],
                      'review_sheets': len(data['review_sheets']) if isinstance(data['review_sheets'], list) else data['review_sheets']})
    return {'files': files, 'candidates': out}


def capture():
    if (OUT / 'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    registry = json.loads((ROOT / 'guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    assert not any(g['cp'] == 'E71D' for g in registry['glyphs'])
    font_facts_ = [facts(ROOT / 'guji-preview-grid/public/fonts' / n) for n in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')]
    assert not any(f['has_E71D'] for f in font_facts_)
    ids = ids_index()
    named = {ch: sorted(set(ids.get(ord(ch), []))) for ch in (HEADWORD, REF_CHAR, '禼', '𠧚', '禸', '冈', '厶', '㔽', '卤')}
    with_rou = sorted({f'U+{code:05X} {chr(code)} {s}' for code, ss in ids.items() for s in ss if '禸' in s})
    both = sorted({f'U+{code:05X} {chr(code)} {s}' for code, ss in ids.items() for s in ss if '⺊' in s and '禸' in s})
    ids_facts = {
        'sources': [str(p.relative_to(ROOT)) for p in (ROOT / 'var/font-audit/0373/babelstone-ids.txt', ROOT / 'var/font-audit/0367/cjkvi-ids.txt')],
        'queries': {q: sorted({f'U+{code:05X} {chr(code)} {s}' for code, ss in ids.items() for s in ss if q in s}) for q in (IDS, '⺊禸', '⿱⺊禸')},
        'with_⺊_and_禸': both,
        'with_禸': with_rou,
        'named': named,
    }
    assert not any(ids_facts['queries'].values())
    # the IDS that hold ⺊ and 禸 in one character are ⿳⺊𠔿禸 or ⿳⺊冈禸 (竊, 𢿝, 𥜽, 𦺃): one ⺊, a frame, the 禸
    assert all('⿳⺊𠔿禸' in x or '⿳⺊冈禸' in x for x in both), both
    irg = json.loads((OUT / 'irg-lookup.json').read_text(encoding='utf-8'))
    location = json.loads((OUT / 'location.json').read_text(encoding='utf-8'))
    draft = ANNOTATION.read_text(encoding='utf-8')
    committed = subprocess.check_output(['git', 'show', 'HEAD:kangxi-gold/annotations/0734.gj'], cwd=ROOT).decode('utf-8')
    sweeps = reviewed(ids)
    with TTFont(FONT0, recalcTimestamp=False) as font0, TTFont(FONT2, recalcTimestamp=False) as font2:
        hashes = verify_donors(font0, font2)
        _unit, _si, inventory = pieces(font0, font2)
        glyph, _parts, _facts, layout, gap = build(font0, font2)
        rough = {'digest': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(), 'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                 'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax], 'unit_distance_units': gap, 'layout': layout}
        head = contours(font2, HEADWORD)
        near = {HEADWORD: {'cp': f'U+{HEADWORD_CP}', 'contours': len(head), 'boxes': [[round(v, 1) for v in bbox(r)] for r in head]},
                REF_CHAR: {'cp': f'U+{REF_CP}', 'contours': 3, 'ids': REF_IDS}}
    write(OUT / 'audit.json', {
        'captured_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'page': 734, 'headword': HEADWORD, 'headword_codepoint': f'U+{HEADWORD_CP}',
        'target': {'ids': IDS, 'units': 'two ⿱⺊禸, the upper one smaller',
                   'unit_frame': f'{REF_CHAR} U+{REF_CP} (⿳⺊冈禸): the contour that holds the highest point, the ⺊ joined to an open 冂',
                   'si': f'厶 U+{SI_CP} (plane0), the whole glyph'},
        'unicode_status': 'independent-codepoint-not-confirmed',
        'transcription': {
            'station': ['【字林】與禼同。蟲名。又人名。又作〈𠧚下禸〉〈㔽下木〉。'],
            'ctext': {'url': 'https://ctext.org/dictionary.pl?if=gb&char=%F0%A0%A8%81', 'retrieved': '2026-11-27',
                      'response_file': 'docs/research/evidence/e71d/ctext-20A01.html', 'response_sha256': sha(OUT / 'ctext-20A01.html'),
                      'text': '《康熙字典·卜部》𠨁：《字林》與禼同。蟲名。又人名。又作〈𠧚下禸〉〈㔽下木〉。',
                      'kaozheng_note': 'none on the page (no 謹按, no 考證)'},
            'reading': ('The entry prints a form after 又作, one cell, directly under 作. The station and ctext describe it as 〈𠧚下禸〉. '
                        'On the user\'s screenshot and on the raw page it is a ⺊ on a small 冂 with a 厶 inside, over a ⺊ on a larger one: '
                        'two ⿱⺊禸, the upper one smaller (the user\'s reading).'),
            'user_decision': '「站方将该字写作〈𠧚下禸〉，不采用」；「以𥜽字（⿳⺊冈禸）为参考字型」；「该字上下同构（都是⿱⺊禸），但上小下大」（2026-11-27）。',
            'draft': {'working_tree_line': next(l for l in draft.split('\n') if DESCRIPTIVE in l),
                      'committed_line': next(l for l in committed.split('\n') if DESCRIPTIVE in l),
                      'working_tree_descriptive_count': draft.count(DESCRIPTIVE), 'committed_descriptive_count': committed.count(DESCRIPTIVE),
                      'working_tree_has_E71D': draft.count(chr(CP)),
                      'note': 'The draft carries the station\'s description 〈𠧚下禸〉 where the form goes. After the insertion the description is '
                              'replaced on disk by U+E71D and left for the proofreading batch.'},
            'raw_page': {'path': '/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0734.jpg', 'sha256': location['sha256'],
                         'size': location['size'], 'cell_xyxy': location['hits']['e71d']['xyxy'], 'template_match': location['hits']['e71d'],
                         'note': 'the form sits in the column of 作, directly under it; one small cell'},
        },
        'near_forms_not_the_target': {
            'measured': near,
            'reading': (f'{HEADWORD} U+{HEADWORD_CP} and {REF_CHAR} U+{REF_CP} are printed in plane2 as ⺊ over 冈 over 禸: the middle is a 冂 '
                        'with a crossed 㐅, and there is one ⺊ only. The target has a small 禸 where they have 冈, and a second ⺊.'),
        },
        'donor_inventory': inventory,
        'rough_composition': rough,
        'fonts_before': font_facts_,
        'ids_search': ids_facts,
        'irg_lookup': irg,
        'site_record': site_record(0x20A01),
        'shape_search': {'spec': 'docs/font-replenishment-spec.md §3.1 (v2)', 'tool': 'tools/dataset/guji_font_sweep.py',
                         'ruler': 'guji_pua_patch.norm_ink + chamfer, every mapped code point from U+2E80 up',
                         'checkpoint_A': 'planef only: the screenshot and the reference 𥜽, the top 5 of each; then both deepened to their top 20',
                         'checkpoint_B': 'the rough composition: plane0, plane2 and planef, the top 20 of each; planef deepened to its top 40. '
                                         'Nothing was refined between the rough composition and this checkpoint; the rough composition is the frozen layout',
                         'reviewed': 'every listed candidate looked at enlarged (the sheets of the sweep tool at 380 px) and described part by part',
                         'limitation': 'Ranking plus review of the listed candidates; not proof that no same-form glyph exists anywhere, and unmapped glyphs, GSUB and format-14 alternates are not swept.',
                         'files': sweeps['files'], 'candidates': sweeps['candidates'], 'result': '未发现同形字'},
        'user_rule': '2026-11-26：不应该追求与截图字形绝对相似，而是应该与小字字体的风格保持一致。',
        'allocation': {'slot': 'E71D', 'note': 'E701 and E704-E71C occupied; E702 and E703 reserved for diagnostics; E71D is the first free slot.'},
        'rollback': {'git_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git', 'rev-parse', 'HEAD:guji-preview-grid/public/fonts/guji-plane0.ttf'], cwd=ROOT, text=True).strip()},
    })
    print(f'Captured identity, raw page location, fonts, {len(sweeps["candidates"])} reviewed candidates, the donor inventory and the draft state')


# --- verification -------------------------------------------------------------------------------------------------

def verify():
    audit = json.loads((OUT / 'audit.json').read_text(encoding='utf-8'))
    base = audit['fonts_before'][0]['sha256']
    before0 = ROOT / f'var/unencoded/kangxi-unencoded/font-backups/guji-plane0.ttf.{base}.ttf'
    if sha(before0) != base:
        raise ValueError('Backup hash differs from the captured baseline')
    recipe = json.loads(RECIPE.read_text(encoding='utf-8'))
    registry = json.loads((ROOT / 'guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    entry = next(g for g in registry['glyphs'] if g['cp'] == 'E71D')
    with TTFont(before0, recalcTimestamp=False) as before, TTFont(FONT0, recalcTimestamp=False) as after, \
            TTFont(FONT2, recalcTimestamp=False) as font2:
        verify_addition(before, after, CP)
        hashes = verify_donors(after, font2, frozen_hashes(recipe))
        if make_recipe(after, font2, hashes) != recipe:
            raise ValueError('The frozen recipe does not reproduce from the native donors')
        built = build_compose(after, recipe)
        name = after.getBestCmap()[CP]
        glyph = after['glyf'][name]
        if built.compile(after['glyf']) != glyph.compile(after['glyf']):
            raise ValueError('The production outline differs from the frozen recipe')
        for tag, expected in recipe['metrics'].items():
            if list(after[tag][name]) != expected:
                raise ValueError(f'{tag} differs from the recipe')
        rejected = []
        for label in ('internal-donor-hash', 'external-donor-hash', 'frozen-outline'):
            bad = copy.deepcopy(recipe)
            if label == 'internal-donor-hash':
                bad['donor_glyph_sha256'][SI_CP] = '0' * 64
            elif label == 'external-donor-hash':
                bad['external_donors'][0]['glyph_sha256'][REF_CP] = '0' * 64
            else:
                bad['approved_glyph']['coordinates'][0][0] += 7
            try:
                build_compose(after, bad)
            except ValueError:
                rejected.append(label)
            else:
                raise ValueError(f'Corrupt {label} was accepted')
        rebuilt, parts, _inventory, layout, gap = build(after, font2)
        if rebuilt.compile(after['glyf']) != glyph.compile(after['glyf']):
            raise ValueError('The generator does not rebuild the production glyph')
        if gap < MIN_UNIT_GAP or layout != recipe['verification']['layout']:
            raise ValueError('The units are too close, or the layout is not the frozen one')
        # The two units are one shape: every pair of parts differs by the one factor, across and down.
        low, up = (Transform(*p['transform']) for p in (parts[0], parts[2]))
        ratio = layout['upper_over_lower']
        if abs(up.xx / low.xx - ratio) > 1e-3 or abs(up.yy / low.yy - ratio) > 1e-3:
            raise ValueError('The upper unit is not the lower one scaled')
        probe = part_probe(CP, FONT0.read_bytes(), after, recipe)
        if probe['iou_whole_vs_union'] < PROBE['union_iou_from'] or max(probe['part_pixels_not_in_whole_ratio']) > PROBE['part_pixels_missing_up_to'] \
                or probe['whole_pixels_outside_parts'] > 0.01 * probe['whole_px']:
            raise ValueError(f'The glyph is not the union of its parts: {probe}')
        if [p['role'] for p in parts] != [c['role'] for c in recipe['components']] or len(parts) != 4:
            raise ValueError('The glyph does not have the four parts expected')
        controls = {}
        for key, role in zip(PART_KEYS, [p['role'] for p in parts]):
            alone = part_probe(CP, FONT0.read_bytes(), after, recipe, drop=role)
            uncovered = probe['whole_px'] - sum(alone['part_px'])          # the ink that is this part's alone
            if abs(uncovered - alone['whole_pixels_outside_parts']) > 0.01 * probe['whole_px']:
                raise ValueError(f'Leaving out {key} does not uncover its own ink')
            controls[key] = {'whole_pixels_uncovered': alone['whole_pixels_outside_parts'], 'share_of_the_glyph': round(uncovered / probe['whole_px'], 4)}
            if uncovered < PROBE['part_share_from'] * probe['whole_px']:
                raise ValueError(f'The probe would not notice the loss of {key}')
        result = {
            'glyph': {'name': name, 'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                      'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax], 'hmtx': list(after['hmtx'][name]),
                      'vmtx': list(after['vmtx'][name]), 'compiled_sha256': hashlib.sha256(glyph.compile(after['glyf'])).hexdigest()},
            'taken': recipe['verification']['taken'], 'layout': layout,
            'part_boxes': {p['role']: [round(v, 2) for v in p['bounds']] for p in parts},
            'unit_distance_units': gap, 'part_probe': probe, 'probe_controls': controls,
            'rebuild_matches_production': True, 'corruption_rejected': rejected,
        }
    others = []
    for old in audit['fonts_before'][1:]:
        current = facts(ROOT / old['path'])
        assert not current['has_E71D']
        current['unchanged_since_baseline'] = current['sha256'] == old['sha256']
        if not old['path'].endswith('guji-large.ttf'):
            assert current['unchanged_since_baseline'], f"{old['path']} changed"
        others.append(current)
    last = entry['history'][-1]
    if (entry['version'] != VERSION or len(entry['history']) != 1 or last['operation'] != 'insert' or last['version'] != VERSION
            or last['results'][0]['sha256_after'] != sha(FONT0) or last['results'][0]['sha256_before'] != base
            or last['results'][0]['source'] != entry['source'] or not last['cache_version'].endswith(STAMP_TAIL)):
        raise ValueError('The registry does not record this insertion as it happened')
    for g in registry['glyphs']:
        if str(FONT0.relative_to(ROOT)) in g['fonts'] and g['sha256_after'][FONT0.name] != sha(FONT0):
            raise ValueError(f'stale plane0 hash on {g["cp"]}')
    final = facts(FONT0)
    if final['cmap'] != audit['fonts_before'][0]['cmap'] + 1 or final['glyph_order'] != audit['fonts_before'][0]['glyph_order'] + 1:
        raise ValueError('cmap or glyphOrder did not grow by exactly one')
    draft = ANNOTATION.read_text(encoding='utf-8')
    record_path = OUT / 'patch-verification.json'
    record = {'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
              'operation': last, 'font_before': audit['fonts_before'][0], 'final_font': final, 'insertion': result, 'other_fonts': others,
              'all_previous_glyphs_and_metrics_unchanged': True, 'registry_shared_hashes_match': True,
              'annotation': {'path': str(ANNOTATION.relative_to(ROOT)), 'working_tree_sha256': sha(ANNOTATION),
                             'working_tree_has_E71D': draft.count(chr(CP)), 'working_tree_descriptive_left': draft.count(DESCRIPTIVE),
                             'baseline': audit['transcription']['draft']},
              'rollback': audit['rollback']}
    if record_path.exists():
        commits = json.loads(record_path.read_text(encoding='utf-8')).get('git_commits')
        if commits:
            record['git_commits'] = commits
    write(record_path, record)
    print(json.dumps({'contours': result['glyph']['contours'], 'points': result['glyph']['points'], 'bbox': result['glyph']['bbox'],
                      'distance': result['unit_distance_units'], 'probe_iou': result['part_probe']['iou_whole_vs_union'],
                      'missing': result['part_probe']['part_pixels_not_in_whole'],
                      'controls': {c: s['share_of_the_glyph'] for c, s in result['probe_controls'].items()},
                      'rejected': result['corruption_rejected']}, ensure_ascii=False, indent=1))
    print('final font', final['sha256'][:12], final['bytes'], 'cmap', final['cmap'], 'glyphOrder', final['glyph_order'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    args = parser.parse_args()
    capture() if args.capture else verify()
