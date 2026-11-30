#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Capture the baseline or verify the recorded insertion of U+E71F ⿰咢卪.

--capture writes audit.json before anything is written; verify() runs after the glyph is in
the font and checks it against the font, the frozen recipe, the registry and the evidence.
It refuses to overwrite the audit.

The form the woodblock of @742 prints in the 卾 entry after 亦作 (「【集韻】逆各切，音諤。口中上卾
也。亦作X。與从邑作鄂者別。」). The station and ctext print it as the description 〈咢卪〉; the user
gave its make: the left half of 卾 and the right half of 卵. The same-form search of spec v2 ran
at both checkpoints; the headword 卾 of plane0, itself printed with a dotted 卩, is the nearest
form and was looked at first.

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

from guji_e_zhi_components import (ROOT, AXIS, BASE, FONT0, CP, IDS, E_CHAR, E_CP, LUAN_CHAR, LUAN_CP, NEAR, HALF_WIDTH, MIN_HALF_GAP,
                                  build, frozen_hashes, make_recipe, pieces, verify_donors)
from guji_pua_patch import build_compose, verify_addition
from guji_songti_components import bbox, contours
from verify_e71c import ids_index, sha, write
from verify_e71a_e71b import part_probe

OUT = ROOT / 'docs/research/evidence/e71f'
ANNOTATION = ROOT / 'datasets/kangxi-gold/annotations/0742.gj'
CRAWL_DB = ROOT / 'var/crawl/kangxi-crawl.sqlite3'
RECIPE = ROOT / 'tools/fonts/sources/e71f-songti-v1.json'
CTEXT = ROOT / 'docs/research/evidence/e71f/ctext-537E.html'
STAMP_TAIL = '-e71d-2-e71e-1-e71f-1'
HEADWORD, HEADWORD_CP = '卾', '537E'
DESCRIPTIVE = '〈咢卪〉'
# What the review made of every planef candidate (no IDS exists there; eye readings on the
# review sheets of the sweep tool).
PLANEF_NOTES = {
    'U+FFED': '实心方块（U+FFED 在这份字体里是缺字符式的实心方块）',
    'U+FE52': '一个圆点（U+FE52 小句点）',
    'U+FF0E': '一个圆点（U+FF0E 全角句点）',
    'U+F8D53': '鄂（⿰咢阝）：右半是阝，不是卪',
    'U+F28A2': '⿰寳阝一类（𨞟？）：左半是寳，不是咢',
    'U+F8071': '⿰⿱罒(三格)王(带撇)阝一类：下部是三横一竖不是亏，右半是阝',
    'U+F7FC3': '⿰⿱帚⺕阝一类（扫雪字头加阝）',
    'U+F5FD2': '⿰⿱⺕巾阝一类（帥的异写加阝）',
    'U+F9482': '㓵（⿰咢刂）：右半是刀（刂），不是卪',
    'U+F8167': '⿰蜀卩：左半是蜀，不是咢',
    'U+F8B63': '⿰寳阝的异写（𨞟？）',
    'U+F910E': '副的异写（⿰畐刂）',
    'U+F2C20': '卵（⿰𠂑卪）：planef 自己的卵——检查点 A 以卵为查询时的自匹配（0.236），不是目标',
    'U+F1CEC': '卿的异写（左半像卵、右半卩）',
    'U+F8E26': '⿱艹⿰丂丂一类：艹下两个曲笔，没有卩',
    'U+F61FF': '上下结构（上辟形下辛形），没有卩',
    'U+F94E8': '卿的异写',
    'U+F00CA': '⿱髟冉一类（髯）：上下结构',
    'U+F9498': '⿰罪卩一类：左半是罪（罒下非），不是咢',
    'U+F122D': '粗线符号（隶一类：肀下水）',
    'U+FCDE4': '⿰壓阝一类：左半是壓（厭下土）',
    'U+F6ED2': '⿰⿱罒勹𠃊阝一类：左半是罒下一个弯钩，加阝',
    'U+F7142': '⿰⿱廿朩阝一类（㮈加阝）',
    'U+F6225': '⿰⿸广䖵阝一类：左半是广下两个虫',
    'U+F122F': '粗线符号（勹下带点）',
    'U+F68C5': '⿰⿱吅干卩一类：左半是吅下干（竖穿过两横、不是亏），右边卩不带点',
    'U+F8B0D': '⿰車卩：左半是車',
    'U+F80A4': '⿰筴阝一类：左半是竹下夹',
    'U+F0F58': '⿱宀⿰田田一类：宝盖下四个田',
    'U+F80CA': '鄝（⿰翏阝）',
    'U+F90D9': '⿰⿱內肉卩一类：左半上下两个肉形，不是咢',
    'U+F278B': '⿰⿱虍呂卩一类：左半是虍头下一个呂形',
    'U+F66DB': '⿰曹卩一类：左半是曹的异写',
    'U+F96FF': '⿰⿱勹革卩一类：左半是勹下一个革',
    'U+F6A79': '⿰⿱艹鬲卩一类：左半是艹下一个鬲',
    'U+F9118': '⿰要卩一类：左半是要（覀下女），不是咢',
    'U+F80B1': '⿰羅阝',
    'U+F8B68': '⿰馬弔',
    'U+F802C': '⿰慶阝',
    'U+F6264': '⿰屈阝',
    'U+FCDED': '⿰壓阝的异写',
    'U+F0F4D': '⿰磨阝',
    'U+F9688': '⿰春卩：左半是春，不是咢',
    'U+F8D4E': '㓵（⿰咢刂）的异写：上面是一个带两道隔的宽框，右半是刀',
    'U+F9943': '⿱丷冊一类（粱字头）：没有卩',
    'U+FCED8': '⿰皕卩一类：左半是两个百上下叠，不是咢',
    'U+F9260': '⿱丷冊一类',
    'U+F0958': '⿱艹弄：上下结构',
    'U+F5CB2': '⿱一死一类：一横下一个死',
    'U+F7EC8': '⿱罒畢（畢上再加罒）',
    'U+F89B6': '寨',
    'U+FC967': '⿰匕句一类（𣬉？）',
    'U+F8AED': '⿱𠮷多一类：士口下多',
    'U+F80B2': '⿰⿱匕夂旨一类',
    'U+F1767': '⿱罒且：上下结构',
    'U+F9685': '⿰女冊',
    'U+F5E25': '⿰召卪：右半与目标一样是带一道斜竖的卪，左半是召（刀下口），不是咢',
    'U+F1557': '符号（卌形：四竖一横）',
    'U+F9172': '⿰帚卩：左半是帚',
    'U+F2349': '实心符号（圆圈里一个卷曲）',
    'U+F24A5': '⿰賣阝',
    'U+F8D88': '⿰經阝',
    'U+F9887': '⿰曷卩：左半是曷，不是咢',
    'U+F5966': '实心符号（黑底白问号）',
    'U+F7316': '⿰農阝',
    'U+F1181': '粗线符号（带卷曲的云形）',
    'U+F7F76': '⿰羽冋',
    'U+FC968': '⿰經阝的异写',
    'U+F82E2': '⿰互阝',
    'U+F9045': '⿰酒阝一类：左半是酒',
    'U+F8061': '⿰賣阝的异写',
    'U+F699F': '⿰壘阝一类：左半是三个田下土',
    'U+F6021': '⿰苦阝',
    'U+F9779': '⿰⿱罒口卩一类（召卩的异写）',
    'U+F1204': '粗线符号（山字形带点）',
    'U+F788C': '⿰馬甾',
    'U+F2402': '粗线符号（黑体：左边⺲、右边刀）',
    'U+F1538': '符号（卌形：四竖一横）',
    'U+F8140': '刖（⿰月刂）：右半是刀',
    'U+F7C00': '⿰經阝的又一写法',
    'U+F234E': '实心符号（黑白同心圆：靶形）',
    'U+F8B7D': '⿰金匚形字一类：左半是金，右半是带匚的字，不是卩',
    'U+F1189': '⿰馬羊',
    'U+F95EA': '⿰隻阝',
    'U+F5A16': '⿰而阝',
    'U+F2CF3': '实心圆（早先轮次读过，同一份字体）',
    'U+F103F': '实心冠形（早先轮次读过，同一份字体）',
    'U+F1209': '粗线符号（早先轮次读过，同一份字体）',
}
# a 卪 with the inner stroke on the right, as in the target, but a 召 on the left
SAME_FORM_CLASSES = {'U+F5E25': 'right half the same as the target (卪 with an inner stroke), left half a 召'}
# ⺊ over a closed, barred box over a 木: 桌 and its variants (the box is a 日 or a 目, closed)
SWEEPS = [('A', 'shape-sweep-A.json'), ('A deepened', 'shape-sweep-A-deep20.json'),
          ('B', 'shape-sweep-B.json'), ('B planef deepened', 'shape-sweep-B-planef40.json')]
# Ink probe: every pixel of every part must be in the glyph. Rendering at 220 px on an
# alphabetic baseline at (44, 400); ink is darker than 128.
PROBE = {'union_iou_from': 0.995, 'part_pixels_missing_up_to': 0.002, 'part_share_from': 0.03}
PART_KEYS = ('咢', '卩带钩', '短斜竖')


def facts(path):
    path = Path(path)
    with TTFont(path, recalcTimestamp=False) as font:
        cmap = font.getBestCmap()
        return {'path': str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path), 'sha256': sha(path),
                'bytes': path.stat().st_size, 'cmap': len(cmap), 'glyph_order': len(font.getGlyphOrder()), 'has_E71F': CP in cmap}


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
        files.append({'checkpoint': label, 'file': f'docs/research/evidence/e71f/{fname}', 'tool_sha256': data['tool_sha256'],
                      'generated_at': data['generated_at'],
                      'queries': [{'name': q['name'], 'ink_box': q['ink_box'], 'path': q.get('path'), 'char': q.get('char'), 'font': q.get('font'),
                                   'sha256': q.get('sha256')} for q in data['queries']],
                      'fonts': [{'font': f['font'], 'sha256': f['sha256'], 'swept': f['swept']} for f in data['fonts']],
                      'review_sheets': len(data['review_sheets']) if isinstance(data['review_sheets'], list) else data['review_sheets']})
    return {'files': files, 'candidates': out}


def near_forms(font0):
    """The headword and the near forms as plane0 prints them: their contours, and the right half of 卾
    against the right half of 卵 (the headword itself carries a dotted 卩 on the right)."""
    out = {}
    for ch in (E_CHAR, LUAN_CHAR) + tuple(c for c, _ in NEAR):
        recs = contours(font0, ch)
        out[f'U+{ord(ch):04X} {ch}'] = {'contours': len(recs), 'boxes': [[round(v, 1) for v in bbox(r)] for r in recs], 'segments': [len(r.value) for r in recs]}
    er = next(r for r in contours(font0, E_CHAR) if bbox(r)[2] == max(bbox(x)[2] for x in contours(font0, E_CHAR)))
    lr = next(r for r in contours(font0, LUAN_CHAR) if bbox(r)[2] == max(bbox(x)[2] for x in contours(font0, LUAN_CHAR)))
    out['right_half_of_卾'] = {'box': [round(v, 1) for v in bbox(er)], 'segments': len(er.value), 'width': round(bbox(er)[2] - bbox(er)[0], 1), 'height': round(bbox(er)[3] - bbox(er)[1], 1)}
    out['right_half_of_卵'] = {'box': [round(v, 1) for v in bbox(lr)], 'segments': len(lr.value), 'width': round(bbox(lr)[2] - bbox(lr)[0], 1), 'height': round(bbox(lr)[3] - bbox(lr)[1], 1)}
    return out


def capture():
    if (OUT / 'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    registry = json.loads((ROOT / 'apps/guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    assert not any(g['cp'] == 'E71F' for g in registry['glyphs']) and all(g['cp'] < 'E71F' for g in registry['glyphs'])
    font_facts_ = [facts(ROOT / 'apps/guji-preview-grid/public/fonts' / n) for n in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')]
    assert not any(f['has_E71F'] for f in font_facts_)
    ids = ids_index()
    named = {ch: sorted(set(ids.get(ord(ch), []))) for ch in (HEADWORD, E_CHAR, LUAN_CHAR, '咢', '卪', '卩', '鄂')}
    ids_facts = {
        'sources': [str(p.relative_to(ROOT)) for p in (ROOT / 'var/font-audit/0373/babelstone-ids.txt', ROOT / 'var/font-audit/0367/cjkvi-ids.txt')],
        'queries': {q: sorted({f'U+{code:05X} {chr(code)} {s}' for code, ss in ids.items() for s in ss if q in s}) for q in (IDS, '咢卪', '⿰咢卪')},
        'with_⿰咢': sorted({f'U+{code:05X} {chr(code)} {s}' for code, ss in ids.items() for s in ss if '⿰咢' in s}),
        'named': named,
    }
    assert not any(ids_facts['queries'].values())
    assert all('卪' not in x for x in ids_facts['with_⿰咢']) and ids_facts['named'][E_CHAR] == ['⿰咢卩'] and ids_facts['named'][LUAN_CHAR] == ['⿰𠂑卪']
    irg = json.loads((OUT / 'irg-lookup.json').read_text(encoding='utf-8'))
    location = json.loads((OUT / 'location.json').read_text(encoding='utf-8'))
    draft = ANNOTATION.read_text(encoding='utf-8')
    committed = committed_annotation(742, ROOT)
    sweeps = reviewed(ids)
    site = site_record(0x537E)
    assert '咢卪' in json.dumps(site, ensure_ascii=False), site
    with TTFont(FONT0, recalcTimestamp=False) as font0:
        hashes = verify_donors(font0)
        _left, _right, inventory = pieces(font0)
        glyph, _parts, _facts, layout, dist = build(font0)
        rough = {'digest': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(), 'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                 'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax], 'layout': layout, 'the_halves': dist}
        near = near_forms(font0)
    rh_e, rh_l = near['right_half_of_卾'], near['right_half_of_卵']
    write(OUT / 'audit.json', {
        'captured_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'page': 742, 'headword': HEADWORD, 'headword_codepoint': f'U+{HEADWORD_CP}',
        'target': {'ids': IDS, 'make': 'the left half of 卾 (its 咢) and the right half of 卵 (its 卪)',
                   'left': f'{E_CHAR} U+{E_CP} (IDS ⿰咢卩) in plane0: every contour but the rightmost (two 口 with their holes, 亏 with its hole)',
                   'right': f'{LUAN_CHAR} U+{LUAN_CP} (IDS ⿰𠂑卪) in plane0: the contour holding the rightmost point (a 卩 with its hook) and the stroke inside it'},
        'unicode_status': 'independent-codepoint-not-confirmed',
        'transcription': {
            'station': site['text_paragraphs'],
            'ctext': {'url': 'https://ctext.org/dictionary.pl?if=gb&char=%E5%8D%BE', 'retrieved': irg['retrieved'],
                      'response_file': str(CTEXT.relative_to(ROOT)), 'response_sha256': sha(CTEXT),
                      'text': '《康熙字典·卩部·九》卾：《集韻》逆各切，音諤。口中上卾也。亦作〈咢卪〉。與从邑作鄂者別。',
                      'kaozheng_note': 'none on the page (no 謹按, no 考證)'},
            'reading': ('The entry prints a form after 亦作, one cell under it: on the user\'s screenshot and on the raw page a 咢 with a 卩 on the '
                        'right that has a short stroke inside it. The station and ctext describe it as 〈咢卪〉.'),
            'user_decision': '「继续将 `⿰咢卪` 补录到小字字体，取卾字的左半边为左侧部件，取卵字的右半边为右侧部件」（2026-11-27）；站方的描述式〈咢卪〉不采用。',
            'draft': {'working_tree_line': next(l for l in draft.split('\n') if DESCRIPTIVE in l),
                      'committed_line': next(l for l in committed.split('\n') if DESCRIPTIVE in l),
                      'working_tree_descriptive_count': draft.count(DESCRIPTIVE), 'committed_descriptive_count': committed.count(DESCRIPTIVE),
                      'working_tree_has_E71F': draft.count(chr(CP)),
                      'note': 'The draft carries the station\'s description 〈咢卪〉 where the form goes. After the insertion the description is '
                              'replaced on disk by U+E71F and left for the proofreading batch.'},
            'raw_page': {'path': '/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0742.jpg', 'sha256': location['sha256'],
                         'size': location['size'], 'cell_xyxy': location['hits']['e71f']['xyxy'], 'template_match': location['hits']['e71f'],
                         'note': 'the form sits in the column of 亦作, directly under it; one small cell'},
        },
        'near_forms_not_the_target': {'measured': near,
                                      'reading': (f'The headword 卾 of plane0 is itself printed as a 咢 with a dotted 卩 on the right: its right half is '
                                                  f'{rh_e["width"]} wide and {rh_e["height"]} high with a small low dot joined to the outline; the right half of 卵 '
                                                  f'is {rh_l["width"]} wide and {rh_l["height"]} high with a slanting stroke in the middle. The two are near forms, not the same '
                                                  'glyph; the target is made as the user specified, with the right half of 卵. 鄂 (⿰咢阝), 咢, 卪 and 卩 are other forms.')},
        'donor_inventory': inventory,
        'rough_composition': rough,
        'fonts_before': font_facts_,
        'ids_search': ids_facts,
        'irg_lookup': irg,
        'site_record': site,
        'shape_search': {'spec': 'docs/font-replenishment-spec.md §3.1 (v2)', 'tool': 'tools/fonts/guji_font_sweep.py',
                         'ruler': 'guji_pua_patch.norm_ink + chamfer, every mapped code point from U+2E80 up',
                         'checkpoint_A': 'planef only: the screenshot and the two donors 卾 and 卵, the top 5 of each; then all deepened to their top 20',
                         'checkpoint_B': 'the rough composition: plane0, plane2 and planef, the top 20 of each; planef deepened to its top 40. '
                                         'Nothing was refined between the rough composition and this checkpoint; the rough composition is the frozen layout',
                         'reviewed': 'every listed candidate looked at enlarged (the sheets of the sweep tool) and described part by part; the headword 卾 itself first',
                         'limitation': 'Ranking plus review of the listed candidates; not proof that no same-form glyph exists anywhere, and unmapped glyphs, GSUB and format-14 alternates are not swept.',
                         'files': sweeps['files'], 'candidates': sweeps['candidates'], 'result': '未发现同形字'},
        'user_rule': '2026-11-26：不应该追求与截图字形绝对相似，而是应该与小字字体的风格保持一致。',
        'allocation': {'slot': 'E71F', 'note': 'E701 and E704-E71E occupied; E702 and E703 reserved for diagnostics; E71F is the first free slot.'},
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
    entry = next(g for g in registry['glyphs'] if g['cp'] == 'E71F')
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
        for label in ('donor-hash-卾', 'donor-hash-卵', 'frozen-outline'):
            bad = copy.deepcopy(recipe)
            if label == 'donor-hash-卾':
                bad['donor_glyph_sha256'][E_CP] = '0' * 64
            elif label == 'donor-hash-卵':
                bad['donor_glyph_sha256'][LUAN_CP] = '0' * 64
            else:
                bad['approved_glyph']['coordinates'][0][0] += 7
            try:
                build_compose(after, bad)
            except ValueError:
                rejected.append(label)
            else:
                raise ValueError(f'Corrupt {label} was accepted')
        rebuilt, parts, _facts, layout, dist = build(after)
        if rebuilt.compile(after['glyf']) != glyph.compile(after['glyf']):
            raise ValueError('The generator does not rebuild the production glyph')
        if layout != recipe['verification']['layout'] or dist != {k: recipe['verification'][k] for k in dist}:
            raise ValueError('The layout or the place of the halves is not the frozen one')
        if dist['half_gap'] < MIN_HALF_GAP * layout['common'][0]:
            raise ValueError(f'The two halves are too close: {dist}')
        if glyph.xMin < AXIS - HALF_WIDTH - 0.5 or glyph.xMax > AXIS + HALF_WIDTH + 0.5 or abs(glyph.yMin - BASE) > 0.5:
            raise ValueError('The glyph does not sit in the em as the layout says')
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
            'taken': recipe['verification']['taken'], 'layout': layout, 'the_halves': dist,
            'part_boxes': {p['role']: [round(v, 2) for v in p['bounds']] for p in parts},
            'part_probe': probe, 'probe_controls': controls,
            'rebuild_matches_production': True, 'corruption_rejected': rejected,
        }
    others = []
    for old in audit['fonts_before'][1:]:
        current = facts(repo_path(old['path']))
        assert not current['has_E71F']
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
                             'working_tree_has_E71F': draft.count(chr(CP)), 'working_tree_descriptive_left': draft.count(DESCRIPTIVE),
                             'baseline': audit['transcription']['draft']},
              'rollback': audit['rollback']}
    if record_path.exists():
        commits = json.loads(record_path.read_text(encoding='utf-8')).get('git_commits')
        if commits:
            record['git_commits'] = commits
    write(record_path, record)
    print(json.dumps({'contours': result['glyph']['contours'], 'points': result['glyph']['points'], 'bbox': result['glyph']['bbox'],
                      'the_halves': dist, 'probe_iou': result['part_probe']['iou_whole_vs_union'],
                      'missing': result['part_probe']['part_pixels_not_in_whole'], 'parts': result['part_probe']['part_px'],
                      'controls': {c: s['share_of_the_glyph'] for c, s in result['probe_controls'].items()},
                      'rejected': result['corruption_rejected']}, ensure_ascii=False, indent=1))
    print('final font', final['sha256'][:12], final['bytes'], 'cmap', final['cmap'], 'glyphOrder', final['glyph_order'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    args = parser.parse_args()
    capture() if args.capture else verify()
