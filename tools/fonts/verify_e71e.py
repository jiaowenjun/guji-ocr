#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Capture the baseline or verify the recorded insertion of U+E71E ⿱㔽木.

--capture writes audit.json before anything is written; verify() runs after the glyph is in
the font and checks it against the font, the frozen recipe, the registry and the evidence.
It refuses to overwrite the audit.

The form the woodblock of @734 prints in the 𠨁 entry under the first 「又作」 form
(「【字林】與禼同。蟲名。又人名。又作X〈㔽下木〉。」). The station and ctext print it as the
description 〈㔽下木〉; the user gave its make: 㔽 without its bottom horizontal, a 木 whose top
meets the bottom of the 口 inside 㔽. The same-form search of spec v2 ran at both checkpoints.

Besides the usual checks verify() compares the ink of the glyph with the ink of its three
parts rendered alone (every pixel of every part in the glyph, each part missed when left out)."""
import argparse
import copy
import hashlib
import json
from guji_pua_patch import repo_path
from font_history import committed_annotation
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fontTools.ttLib import TTFont

from guji_yun_mu_components import (ROOT, FONT0, CP, IDS, YUN_CHAR, YUN_CP, MU_CHAR, MU_CP, ANALOGUES, TOUCH_UP_TO, UPPER, MU_ACROSS,
                                    build, frozen_hashes, make_recipe, pieces, verify_donors)
from guji_pua_patch import build_compose, verify_addition
from guji_songti_components import bbox, contours
from verify_e71c import ids_index, sha, write
from verify_e71a_e71b import part_probe

OUT = ROOT / 'docs/research/evidence/e71e'
ANNOTATION = ROOT / 'datasets/kangxi-gold/annotations/0734.gj'
CRAWL_DB = ROOT / 'var/crawl/kangxi-crawl.sqlite3'
RECIPE = ROOT / 'tools/fonts/sources/e71e-songti-v1.json'
CTEXT = ROOT / 'docs/research/evidence/e71d/ctext-20A01.html'      # the page of the same entry, saved at E71D
STAMP_TAIL = '-e71c-1-e71d-2-e71e-1'
HEADWORD, HEADWORD_CP = '𠨁', '20A01'
DESCRIPTIVE = '〈㔽下木〉'
FIRST_FORM = '\ue71d'
# What the review made of every planef candidate (no IDS exists there; eye readings on the
# review sheets of the sweep tool).
PLANEF_NOTES = {
    'U+2F7E': '康熙部首「木」U+2F7E：就是木',
    'U+2F77': '康熙部首「糸」U+2F77',
    'U+FC7CD': '粗线符号（A 形，内有小方框）',
    'U+F1963': '粗线符号（小形，中竖长）',
    'U+F7882': '束（木中套口，口里两笔）：口在木中间，上面没有⺊',
    'U+F000D': '面一类（顶横下一竖，冂内井形隔档）',
    'U+F0F34': '⺊下目（三横的方框）：框是目，下面没有木',
    'U+F05CA': '⺊下目（三横的方框）：框是目，下面没有木',
    'U+FC7B5': '粗线符号：木',
    'U+F13BE': '粗线符号（八形下一个十字）',
    'U+F1364': '实心三角形上加一横一竖（符号）',
    'U+F5E31': '宋一类（头上一撇的宀头下木）：没有口',
    'U+F69CF': '永',
    'U+FC68D': '粗线符号（实心箭头下一个小框）',
    'U+F2331': '桑',
    'U+F03B7': '桌（⺊日木）：日是封口的，里面两道横',
    'U+F0F95': '粗线符号（隶一类）',
    'U+F0DCF': '乘（北下木）',
    'U+F4004': '篆书密笔（鬻一类）',
    'U+F4223': '篆书密笔（上下卷曲的虫形）',
    'U+F5E77': '囬一类：顶横下冂内十字隔档',
    'U+F5903': '粗线符号（丞一类，上有目形）',
    'U+F064D': '衙',
    'U+FCB72': '㫃一类（方字带撇）',
    'U+F0677': '冏一类：冂内两个小口，顶上一横——没有木',
    'U+FCF86': '虜一类（虍头下田）',
    'U+F2855': '書',
    'U+F16CE': '⺊下一个回形框（顶上一点）：下面没有木',
    'U+F1794': '壶一类：士下田形框',
    'U+F2364': '粗线符号（木，撇捺连成拱形）',
    'U+FC51B': '米字符号（八方线条带圆点）',
    'U+F121C': '粗线符号（丷夹一竖）',
    'U+F1208': '粗线符号（小上加两点）',
    'U+FC838': '粗线符号（屮形带长竖）',
    'U+F25EF': '耒的异写（三横一竖带钩）：没有框',
    'U+F129F': '木两侧各一个口（㯻一类）：口在木的两旁，不在上面',
    'U+F1E3E': '粗线符号：米',
    'U+F0E97': '篆书（蜀一类，勹内有虫）',
    'U+F072D': '乘（北下木）',
    'U+FC89C': '荣的异写（艹头下木）',
    'U+FC5E4': '粗线符号（羊）',
    'U+F7291': '棐（非下木）',
    'U+F627E': '棐的异写（非下木）',
    'U+F9A75': '桌的异写（⺊目木）：目是封口的',
    'U+F12C3': '来的异写',
    'U+F5F88': '来的异写',
    'U+F10CD': '来的异写',
    'U+F8D43': '来的异写',
    'U+F64BA': '来的异写',
    'U+F6B94': '来的异写',
    'U+F94F0': '桌的异写（⺊目木）：目封口',
    'U+F42BD': '宀头下一个卷曲的田形：没有木',
    'U+F8D40': '来的异写',
    'U+F271D': '粗线符号（東：木上套方框）',
    'U+F12A5': '来的异写',
    'U+F5609': '乘的异写（北下木）',
    'U+F5EDB': '乘（⿱丿来）',
    'U+F6EF0': '来的异写',
    'U+F9440': '粗线符号（東：木上套框）',
    'U+F812F': '乘（⿱丿来）',
    'U+F29B8': '茶的异写',
    'U+F18CD': '来的异写',
    'U+F0A14': '乘的异写（北下木）',
    'U+F42CD': '篆书密笔（雨头下卷曲的虫形）',
    'U+F6411': '桌的异写（⺊日木）',
    'U+F8FDA': '桌的异写（⺊日木）',
    'U+F148E': '粗线符号（帚一类：顶上两竖下一个框）',
    'U+F42B0': '乘的异写（北下木）',
    'U+F4979': '篆书密笔（蚕一类）',
    'U+FCC9D': '乘的异写（北下木）',
    'U+F5932': '業一类（业头下竖笔）',
    'U+F50A6': '粗线符号（車的印章体）',
    'U+F310C': '粗线符号（業一类，上有角）',
    'U+F6D48': '耒的异写（⿻一未）',
    'U+F995A': '⿰彳盾一类（目测）',
    'U+F15B6': '同一个框，框内是夂一类（目测；放大核对：没有文的横画）',
    'U+FC6B1': '实心三角形',
    'U+FC712': '兩一类（冂内两个人形）',
    'U+F4EB1': '篆书（方框下多道弯笔垂下）',
    'U+F4702': '篆书（釁一类密笔）',
    'U+F59E6': '粗线符号',
    'U+FC6BA': '实心符号（壶形）',
    'U+F4AA8': '毌一类',
    'U+F95B5': '同一个框，框内是壬一类（目测）',
    'U+F0D7E': '篆书密笔',
    'U+F5B2B': '東（实心）',
    'U+F4D2D': '实心篆书（㡀一类：两弯竖夹尖笔）',
    'U+F13CF': '篆书（帶腿的框，内有人形）',
    'U+F8A55': '同一个框（底边封口），框内是乂（目测）',
    'U+F13CE': '篆书（框内两笔）',
    'U+F18E3': '篆书（車）',
    'U+F6F3D': '同一个框（上横之上升出一竖），框内是离一类（目测）',
    'U+F6F3E': '同一个框（上横之上升出一竖），框内是馬一类（目测）',
    'U+F8486': '密笔（巢一类）',
    'U+F4B9C': '篆书密笔',
    'U+F52C3': '篆书（帶框的團一类密笔）',
    'U+F1434': '符号（山与横）',
}
# ⺊ over a closed, barred box over a 木: 桌 and its variants (the box is a 日 or a 目, closed)
SAME_FORM_CLASSES = {'U+F03B7': '⺊ over a closed, barred box over a 木 (桌 and its variants)', 'U+F9A75': '⺊ over a closed, barred box over a 木 (桌 and its variants)', 'U+F94F0': '⺊ over a closed, barred box over a 木 (桌 and its variants)', 'U+F6411': '⺊ over a closed, barred box over a 木 (桌 and its variants)', 'U+F8FDA': '⺊ over a closed, barred box over a 木 (桌 and its variants)'}
SWEEPS = [('A', 'shape-sweep-A.json'), ('A deepened', 'shape-sweep-A-deep20.json'),
          ('B', 'shape-sweep-B.json'), ('B planef deepened', 'shape-sweep-B-planef40.json')]
# Ink probe: every pixel of every part must be in the glyph. Rendering at 220 px on an
# alphabetic baseline at (44, 400); ink is darker than 128.
PROBE = {'union_iou_from': 0.995, 'part_pixels_missing_up_to': 0.002, 'part_share_from': 0.03}
PART_KEYS = ('外框', '小口', '木')


def facts(path):
    path = Path(path)
    with TTFont(path, recalcTimestamp=False) as font:
        cmap = font.getBestCmap()
        return {'path': str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path), 'sha256': sha(path),
                'bytes': path.stat().st_size, 'cmap': len(cmap), 'glyph_order': len(font.getGlyphOrder()), 'has_E71E': CP in cmap}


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
                                'class': SAME_FORM_CLASSES.get(cp)})
        files.append({'checkpoint': label, 'file': f'docs/research/evidence/e71e/{fname}', 'tool_sha256': data['tool_sha256'],
                      'generated_at': data['generated_at'],
                      'queries': [{'name': q['name'], 'ink_box': q['ink_box'], 'path': q.get('path'), 'char': q.get('char'), 'font': q.get('font'),
                                   'sha256': q.get('sha256')} for q in data['queries']],
                      'fonts': [{'font': f['font'], 'sha256': f['sha256'], 'swept': f['swept']} for f in data['fonts']],
                      'review_sheets': len(data['review_sheets']) if isinstance(data['review_sheets'], list) else data['review_sheets']})
    return {'files': files, 'candidates': out}


def analogues(font0):
    """How 桌 and 呆 (a box over a 木) are built in this font: the 木 under each against the 木 alone."""
    mu = bbox(contours(font0, MU_CHAR)[0])
    out = {}
    for ch, cp in ANALOGUES:
        recs = contours(font0, ch)
        boxes = [bbox(r) for r in recs]
        wood = next(i for i, b in enumerate(boxes) if b[1] == min(x[1] for x in boxes))     # the 木: the contour reaching lowest
        box = next(i for i, b in enumerate(boxes) if b[3] == max(x[3] for x in boxes))      # the box with what is above it
        b, w = boxes[box], boxes[wood]
        out[f'U+{cp}'] = {'contours': len(recs), 'boxes': [[round(v, 1) for v in x] for x in boxes],
                          'mu_vertical_scale': round((w[3] - w[1]) / (mu[3] - mu[1]), 4), 'mu_width_scale': round((w[2] - w[0]) / (mu[2] - mu[0]), 4),
                          'mu_top_over_box_bottom': round(w[3] - b[1], 1)}
    return out


def capture():
    if (OUT / 'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    registry = json.loads((ROOT / 'apps/guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    assert not any(g['cp'] == 'E71E' for g in registry['glyphs']) and all(g['cp'] < 'E71E' for g in registry['glyphs'])
    font_facts_ = [facts(ROOT / 'apps/guji-preview-grid/public/fonts' / n) for n in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')]
    assert not any(f['has_E71E'] for f in font_facts_)
    ids = ids_index()
    named = {ch: sorted(set(ids.get(ord(ch), []))) for ch in (HEADWORD, YUN_CHAR, MU_CHAR, '回', '桌', '呆')}
    ids_facts = {
        'sources': [str(p.relative_to(ROOT)) for p in (ROOT / 'var/font-audit/0373/babelstone-ids.txt', ROOT / 'var/font-audit/0367/cjkvi-ids.txt')],
        'queries': {q: sorted({f'U+{code:05X} {chr(code)} {s}' for code, ss in ids.items() for s in ss if q in s}) for q in (IDS, '㔽木', '⿱㔽')},
        'with_㔽': sorted({f'U+{code:05X} {chr(code)} {s}' for code, ss in ids.items() for s in ss if '㔽' in s}),
        'named': named,
    }
    assert not any(ids_facts['queries'].values())
    irg = json.loads((OUT / 'irg-lookup.json').read_text(encoding='utf-8'))
    location = json.loads((OUT / 'location.json').read_text(encoding='utf-8'))
    e71d = json.loads((ROOT / 'docs/research/evidence/e71d/location.json').read_text(encoding='utf-8'))
    assert location['hits']['e71e']['xyxy'][1] >= e71d['hits']['e71d']['xyxy'][3]            # the cell comes after the E71D cell in the column
    draft = ANNOTATION.read_text(encoding='utf-8')
    committed = committed_annotation(734, ROOT)
    sweeps = reviewed(ids)
    with TTFont(FONT0, recalcTimestamp=False) as font0:
        hashes = verify_donors(font0)
        _frame, _kou, _mu, inventory = pieces(font0)
        glyph, _parts, _facts, layout, dist = build(font0)
        rough = {'digest': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(), 'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                 'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax], 'layout': layout, 'distances': dist, 'the_cut': _facts['the_cut']}
        near = analogues(font0)
    write(OUT / 'audit.json', {
        'captured_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'page': 734, 'headword': HEADWORD, 'headword_codepoint': f'U+{HEADWORD_CP}',
        'target': {'ids': IDS, 'make': '㔽 without its bottom horizontal, over a 木 whose top meets the bottom line of the 口 inside 㔽',
                   'upper': f'{YUN_CHAR} U+{YUN_CP} (⿱⺊回) in plane0: its outer contour with the bottom horizontal taken out, and its inner 口',
                   'lower': f'{MU_CHAR} U+{MU_CP} (plane0), the whole glyph, its width kept and pressed down'},
        'unicode_status': 'independent-codepoint-not-confirmed',
        'transcription': {
            'station': ['【字林】與禼同。蟲名。又人名。又作〈𠧚下禸〉〈㔽下木〉。'],
            'ctext': {'url': 'https://ctext.org/dictionary.pl?if=gb&char=%F0%A0%A8%81', 'retrieved': '2026-11-27',
                      'response_file': str(CTEXT.relative_to(ROOT)), 'response_sha256': sha(CTEXT),
                      'text': '《康熙字典·卜部》𠨁：《字林》與禼同。蟲名。又人名。又作〈𠧚下禸〉〈㔽下木〉。',
                      'kaozheng_note': 'none on the page (no 謹按, no 考證); the page was saved for U+E71D, the form before this one in the same entry'},
            'reading': ('The entry prints two forms after 又作. The first is U+E71D (done); the second, one cell under it, is on the user\'s '
                        'screenshot and on the raw page a 卝 over a 口 with a 木 under it whose horizontal is as wide as the glyph. '
                        'The station and ctext describe it as 〈㔽下木〉.'),
            'user_decision': '「继续将 ⿱㔽木 补录到小字字体…（㔽字去掉底部的横画，木字顶部与㔽内的口的底部相接）」；站方的描述式〈㔽下木〉不采用（2026-11-27）。',
            'draft': {'working_tree_line': next(l for l in draft.split('\n') if DESCRIPTIVE in l),
                      'committed_line': next(l for l in committed.split('\n') if DESCRIPTIVE in l),
                      'working_tree_descriptive_count': draft.count(DESCRIPTIVE), 'committed_descriptive_count': committed.count(DESCRIPTIVE),
                      'working_tree_has_E71D': draft.count(FIRST_FORM), 'working_tree_has_E71E': draft.count(chr(CP)),
                      'note': 'The draft carries the station\'s description 〈㔽下木〉 where the form goes. After the insertion the description is '
                              'replaced on disk by U+E71E and left for the proofreading batch.'},
            'raw_page': {'path': '/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0734.jpg', 'sha256': location['sha256'],
                         'size': location['size'], 'cell_xyxy': location['hits']['e71e']['xyxy'], 'template_match': location['hits']['e71e'],
                         'e71d_cell_above': e71d['hits']['e71d']['xyxy'],
                         'note': 'the form sits in the column of 作, the cell under the U+E71D cell; one small cell'},
        },
        'what_differs_from_the_woodblock': (
            'The woodblock prints 卝 (two short verticals) over a single 口 whose bottom is open, the 木 joined under it. The glyph takes the '
            'small font\'s 㔽, which is one ⺊ over 回: its outer frame is opened at the bottom as the user asked, and the inner 口 of 回 stays, '
            'closed, with the top of the 木 meeting its bottom line. The 丷 of the 木 sit in the opening beside the vertical.'),
        'analogues_in_the_font': {'measured': near,
                                  'reading': ('桌 and 呆 stack a box over a 木: there the 木 keeps its width and is pressed down, the box is narrower '
                                              'than the 木 and centred on its vertical, and the vertical of the 木 enters the bottom bar of the box. '
                                              'The glyph keeps the width and the centring; its 木 only meets the bottom line of the inner 口 (the user\'s '
                                              'relation) and is pressed down as far as the height needs.')},
        'donor_inventory': inventory,
        'rough_composition': rough,
        'fonts_before': font_facts_,
        'ids_search': ids_facts,
        'irg_lookup': irg,
        'site_record': site_record(0x20A01),
        'shape_search': {'spec': 'docs/font-replenishment-spec.md §3.1 (v2)', 'tool': 'tools/fonts/guji_font_sweep.py',
                         'ruler': 'guji_pua_patch.norm_ink + chamfer, every mapped code point from U+2E80 up',
                         'checkpoint_A': 'planef only: the screenshot and the two donors 㔽 and 木, the top 5 of each; then all deepened to their top 20',
                         'checkpoint_B': 'the rough composition: plane0, plane2 and planef, the top 20 of each; planef deepened to its top 40. '
                                         'Nothing was refined between the rough composition and this checkpoint; the rough composition is the frozen layout',
                         'reviewed': 'every listed candidate looked at enlarged (the sheets of the sweep tool) and described part by part',
                         'limitation': 'Ranking plus review of the listed candidates; not proof that no same-form glyph exists anywhere, and unmapped glyphs, GSUB and format-14 alternates are not swept.',
                         'files': sweeps['files'], 'candidates': sweeps['candidates'], 'result': '未发现同形字'},
        'user_rule': '2026-11-26：不应该追求与截图字形绝对相似，而是应该与小字字体的风格保持一致。',
        'allocation': {'slot': 'E71E', 'note': 'E701 and E704-E71D occupied; E702 and E703 reserved for diagnostics; E71E is the first free slot.'},
        'rollback': {'git_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git', 'rev-parse', 'HEAD:apps/guji-preview-grid/public/fonts/guji-plane0.ttf'], cwd=ROOT, text=True).strip()},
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
    registry = json.loads((ROOT / 'apps/guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    entry = next(g for g in registry['glyphs'] if g['cp'] == 'E71E')
    with TTFont(before0, recalcTimestamp=False) as before, TTFont(FONT0, recalcTimestamp=False) as after:
        verify_addition(before, after, CP)
        hashes = verify_donors(after, frozen_hashes(recipe))
        if make_recipe(after, hashes) != recipe:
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
        for label in ('donor-hash-㔽', 'donor-hash-木', 'frozen-outline'):
            bad = copy.deepcopy(recipe)
            if label == 'donor-hash-㔽':
                bad['donor_glyph_sha256'][YUN_CP] = '0' * 64
            elif label == 'donor-hash-木':
                bad['donor_glyph_sha256'][MU_CP] = '0' * 64
            else:
                bad['approved_glyph']['coordinates'][0][0] += 7
            try:
                build_compose(after, bad)
            except ValueError:
                rejected.append(label)
            else:
                raise ValueError(f'Corrupt {label} was accepted')
        rebuilt, parts, inventory, layout, dist = build(after)
        if rebuilt.compile(after['glyf']) != glyph.compile(after['glyf']):
            raise ValueError('The generator does not rebuild the production glyph')
        if layout != recipe['verification']['layout'] or dist != {k: recipe['verification'][k] for k in dist}:
            raise ValueError('The layout or the place of the 木 is not the frozen one')
        if dist['mu_to_inner_kou'] > TOUCH_UP_TO or inventory['the_cut']['lost_elsewhere_px'] or inventory['the_cut']['added_px']:
            raise ValueError(f'The 木 does not meet the 口, or the cut is not the bottom horizontal alone: {dist} {inventory["the_cut"]}')
        if abs(parts[0]['transform'][0] - UPPER) > 1e-9 or abs(parts[2]['transform'][0] - MU_ACROSS) > 1e-9:
            raise ValueError('㔽 or the 木 is not at the scale of the generator')
        probe = part_probe(CP, FONT0.read_bytes(), after, recipe)
        if probe['iou_whole_vs_union'] < PROBE['union_iou_from'] or max(probe['part_pixels_not_in_whole_ratio']) > PROBE['part_pixels_missing_up_to'] \
                or probe['whole_pixels_outside_parts'] > 0.01 * probe['whole_px']:
            raise ValueError(f'The glyph is not the union of its parts: {probe}')
        if [p['role'] for p in parts] != [c['role'] for c in recipe['components']] or len(parts) != 3:
            raise ValueError('The glyph does not have the three parts expected')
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
            'taken': recipe['verification']['taken'], 'layout': layout, 'where_the_mu_stands': dist, 'the_cut': inventory['the_cut'],
            'part_boxes': {p['role']: [round(v, 2) for v in p['bounds']] for p in parts},
            'part_probe': probe, 'probe_controls': controls,
            'rebuild_matches_production': True, 'corruption_rejected': rejected,
        }
    others = []
    for old in audit['fonts_before'][1:]:
        current = facts(repo_path(old['path']))
        assert not current['has_E71E']
        current['unchanged_since_baseline'] = current['sha256'] == old['sha256']
        if not old['path'].endswith('guji-large.ttf'):
            assert current['unchanged_since_baseline'], f"{old['path']} changed"
        others.append(current)
    last = entry['history'][-1]
    if (entry['version'] != 1 or len(entry['history']) != 1 or last['operation'] != 'insert' or last['version'] != 1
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
                             'working_tree_has_E71E': draft.count(chr(CP)), 'working_tree_descriptive_left': draft.count(DESCRIPTIVE),
                             'baseline': audit['transcription']['draft']},
              'rollback': audit['rollback']}
    if record_path.exists():
        commits = json.loads(record_path.read_text(encoding='utf-8')).get('git_commits')
        if commits:
            record['git_commits'] = commits
    write(record_path, record)
    print(json.dumps({'contours': result['glyph']['contours'], 'points': result['glyph']['points'], 'bbox': result['glyph']['bbox'],
                      'where_the_mu_stands': dist, 'the_cut': result['the_cut'], 'probe_iou': result['part_probe']['iou_whole_vs_union'],
                      'missing': result['part_probe']['part_pixels_not_in_whole'], 'parts': result['part_probe']['part_px'],
                      'controls': {c: s['share_of_the_glyph'] for c, s in result['probe_controls'].items()},
                      'rejected': result['corruption_rejected']}, ensure_ascii=False, indent=1))
    print('final font', final['sha256'][:12], final['bytes'], 'cmap', final['cmap'], 'glyphOrder', final['glyph_order'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    args = parser.parse_args()
    capture() if args.capture else verify()
