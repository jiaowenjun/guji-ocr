#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Capture the baseline or verify the recorded insertion of U+E71C ⿱卤𫶧.

--capture writes audit.json before anything is written; verify() runs after the glyph is in
the font and checks it against the font, the frozen recipe, the registry and the evidence.
It refuses to overwrite the audit.

The form the woodblock of @734 prints under 作 in the 𠧼 entry (「【字彙補】古文粟字。註詳
米部六畫。亦作X𥹟。」). The station and ctext print it as the description 〈卤下巛〉, which the
user rejected: it is 卤 over the three strokes of 𫶧. The top is the 卤 of 𠨄, the bottom the
𫶧 of 㐬. The same-form search of spec v2 (docs/font-replenishment-spec.md §3.1) ran at both
checkpoints and found nothing.

Besides the usual checks verify() compares the ink of the glyph with the ink of its parts
rendered alone: every pixel of every part has to be in the glyph.
"""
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

from guji_ge_bi_components import _sample
from guji_lu_liu_components import (ROOT, FONT0, FONT2, CP, IDS, ANALOG_CP, BOTTOM_CHAR, BOTTOM_CP, TOP_CHAR, TOP_CP, MIN_PART_GAP,
                                    analogue, build, frozen_hashes, make_recipe, pieces, verify_donors)
from guji_pua_patch import build_compose, verify_addition
from guji_songti_components import contours
from verify_e71a_e71b import part_probe

OUT = ROOT / 'docs/research/evidence/e71c'
ANNOTATION = ROOT / 'datasets/kangxi-gold/annotations/0734.gj'
CRAWL_DB = ROOT / 'var/crawl/kangxi-crawl.sqlite3'
STAMP_TAIL = '-e71b-1-e71c-1'
# What the review made of every planef candidate (no IDS exists there; eye readings on the
# review sheets of the sweep tool), and of the few encoded code points the local IDS snapshot
# does not list.
PLANEF_NOTES = {
    'U+F033F': '東', 'U+F05F3': '寶一类（宀下密笔）', 'U+F0A79': '𠨄一族：⺊加方框（框内是曲笔，不是㐅），下为冂内存口',
    'U+F0D21': '篆书（冂形框内存横与口）', 'U+F0D6A': '𠨄的篆书写法一类（卤下冂内存乂）', 'U+F1031': '亠下曲笔与长竖带钩（㐬异体一类，无方框）',
    'U+F10BB': '篆书（冂形框内存人形曲笔）', 'U+F10D1': '高一类（亠、口、冂、口）', 'U+F122A': '金一类（实心）',
    'U+F1236': '寶一类（宀下密笔）', 'U+F12B8': '𠨄一族（方框内乂，冂内乂）', 'U+F13CF': '篆书（帶腿的框，内有人形）',
    'U+F141A': '篆书（馬一类）', 'U+F1441': '⺊下一道横挂两弯笔（卝一类），再下𫶧三笔', 'U+F147C': '实心篆书（亠下口与冂，高一类）',
    'U+F1488': '魚旁密笔（鯱一类）', 'U+F148B': '实心篆书（曲一类：上日形、下撇捺）', 'U+F15F4': '篆书（曹一类：一横下带框的田）',
    'U+F16FF': '亡下𫶧（㟴一类）', 'U+F17F6': '東（实心）', 'U+F17F7': '東（实心）',
    'U+F185A': '一竖在一横上（带左撇），下为𫶧三笔（无方框）', 'U+F18E3': '篆书（車）', 'U+F1C04': '⺊下曲笔与折笔（无方框）',
    'U+F242B': '高一类（亠、口、冂）', 'U+F2662': '篆书密笔（左口右邑一类）', 'U+F296F': '⺊下方框内一横，下为冂内存丿',
    'U+F32D1': '密笔（爛一类）', 'U+F340C': '密笔', 'U+F3411': '密笔',
    'U+F3432': '密笔', 'U+F344A': '密笔（懈一类）', 'U+F3508': '篆书密笔（爐一类）',
    'U+F3532': '密笔（爨一类）', 'U+F3537': '篆书（火下一横与亘）', 'U+F353D': '密笔',
    'U+F3A53': '火旁（火下翟）', 'U+F3A59': '火旁密笔（火下闌）', 'U+F3A66': '篆书（齒一类密笔）',
    'U+F3C50': '𠨄的篆书写法：⺊、框内㐅，框腿下伸围成带小口的圆框——下面不是𫶧的三笔', 'U+F3DFD': '密笔（糸一类）', 'U+F4702': '篆书（釁一类密笔）',
    'U+F4B20': '篆书密笔（獸一类）', 'U+F4B70': '𠨄的篆书写法：⺊、框内㐅，框的两腿直接下伸成两道弯笔——下面不是𫶧的三笔', 'U+F4B9C': '篆书密笔',
    'U+F4D2D': '实心篆书（㡀一类：两弯竖夹尖笔）', 'U+F4E94': '密笔（蟲一类）', 'U+F4EB1': '篆书（方框下多道弯笔垂下）',
    'U+F4F94': '密笔（籬一类）', 'U+F4FE2': '篆书（獸一类，下带圓点）', 'U+F506C': '篆书密笔（闌一类）',
    'U+F51FF': '𠨄的篆书写法：⺊、框内㐅，框腿下伸围成带小口的圆框——下面不是𫶧的三笔', 'U+F527E': '篆书密笔（攀一类）', 'U+F52C3': '篆书（帶框的團一类密笔）',
    'U+F5314': '篆书密笔（爐一类）', 'U+F533D': '密笔（儯一类）', 'U+F5414': '密笔（關一类）',
    'U+F542E': '密笔（爨一类）', 'U+F5627': '篆书密笔（關一类）', 'U+F59AA': '亠下曲笔与折笔（㐬异体一类，无方框）',
    'U+F59D9': '篆书（上点、弯框、下两腿）', 'U+F5ADF': '𠨄一族：⺊加方框（框内是曲笔，不是㐅），下为冂内存口', 'U+F5B2B': '東（实心）',
    'U+F5B7E': '寅一类（宀下由与儿）', 'U+F5F9A': '寶一类（宀下串与儿）', 'U+F6027': '亠下人形与折笔（㐬异体，无方框）',
    'U+F63E2': '𠨄一族：⺊下带两道横的方框（目一类），下为冋', 'U+F6819': '亠下两个人形与儿（㐬异体）', 'U+F682E': '㐬的下部换成皿（亠、厶、皿）',
    'U+F6837': '㐬的手写体一类，下部是𫶧', 'U+F6A65': '密笔（齒下土）', 'U+F6F9A': '寥一类（宀下翏）',
    'U+F7083': '鬲一类', 'U+F7128': '鳥一类', 'U+F7144': '高',
    'U+F72BE': '亠下带两道横的方框与长底横，再下𫶧三笔（无⺊、无㐅）', 'U+F7439': '⺊下丷与木（无方框）', 'U+F757F': '亠下大与冂内存厶',
    'U+F7703': '亡下𫶧（㟴一类）', 'U+F79AF': '亠下一道曲笔与一横，再下𫶧三笔（无⺊、无方框）', 'U+F7B09': '亠下曲笔，再下𫶧（㐬异体，无方框）',
    'U+F7B3E': '亞一类（宀下亞与儿）', 'U+F7E9D': '㐬的异体（厶拆成两笔），下部是𫶧', 'U+F8486': '密笔（巢一类）',
    'U+F8545': '寵一类（宀下由与折笔）', 'U+F868A': '書一类', 'U+F8E1D': '⺊下冂内存口（冏一类）',
    'U+F9131': '鳥一类', 'U+F938E': '窵一类（穴下貝与儿）', 'U+F93EC': '荒一类（艹下亡）',
    'U+F943B': '篆书（外框内存成对小弯笔）', 'U+F9AA6': '東', 'U+FC642': '東',
    'U+FC712': '兩一类（实心，冂内人形）', 'U+FC8D3': '密笔（癹一类）', 'U+FC90A': '宀下田与儿',
    'U+FCA4A': '寶一类（宀下珍、貝）',
}
# ⺊ over a frame, something else inside or below; and the three strokes of 𫶧 under something else
SAME_TOP = ['U+20A04', 'U+213B1', 'U+2E355', 'U+2E3BB', 'U+F0A79', 'U+F0D6A', 'U+F12B8', 'U+F1441', 'U+F296F', 'U+F3C50', 'U+F4B70', 'U+F51FF', 'U+F5ADF', 'U+F63E2', 'U+F8E1D']
SAME_BOTTOM = ['U+200E4', 'U+21A47', 'U+24F47', 'U+2BBC3', 'U+2D15F', 'U+2E355', 'U+2E3BB', 'U+2E3C7', 'U+342C', 'U+37A9', 'U+3829', 'U+F1441', 'U+F16FF', 'U+F185A', 'U+F6837', 'U+F72BE', 'U+F7703', 'U+F79AF', 'U+F7B09', 'U+F7E9D']
SWEEPS = [('A', 'shape-sweep-A.json'), ('A deepened', 'shape-sweep-A-deep20.json'),
          ('B', 'shape-sweep-B.json'), ('B planef deepened', 'shape-sweep-B-planef40.json')]
# Ink probe: every pixel of every part must be in the glyph. Rendering at 220 px on an
# alphabetic baseline at (44, 400); ink is darker than 128.
PROBE = {'union_iou_from': 0.995, 'part_pixels_missing_up_to': 0.002}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def facts(path):
    path = Path(path)
    with TTFont(path, recalcTimestamp=False) as font:
        cmap = font.getBestCmap()
        return {'path': str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path), 'sha256': sha(path),
                'bytes': path.stat().st_size, 'cmap': len(cmap), 'glyph_order': len(font.getGlyphOrder()), 'has_E71C': CP in cmap}


def ids_index():
    index = {}
    for path in (ROOT / 'var/font-audit/0373/babelstone-ids.txt', ROOT / 'var/font-audit/0367/cjkvi-ids.txt'):
        for line in path.read_text(encoding='utf-8').splitlines():
            if line.startswith('U+'):
                head, _char, ids = line.split('\t')[:3]
                index.setdefault(int(head[2:], 16), []).append(ids.lstrip('^').split('$')[0])
    return index


def site_record():
    db = sqlite3.connect(CRAWL_DB)
    row = db.execute('SELECT record_json FROM entries WHERE codepoint=?', (str(0x209FC),)).fetchone()   # a decimal string
    db.close()
    rec = json.loads(row[0])
    return {'codepoint': rec['unicode'], 'pua_other': rec['pua_other'], 'radical': rec.get('radical'),
            'tongwen_edition': rec.get('tongwen_edition'), 'wuying_edition': rec.get('wuying_edition'),
            'text_paragraphs': rec['text_paragraphs']}


def crossings(rec, heights):
    """Where a contour crosses given heights: an open frame shows its two walls only."""
    _points, edges = _sample(rec)
    out = {}
    for yy in heights:
        xs = []
        for s, e in edges:
            if (s[1] - yy) * (e[1] - yy) <= 0 and s[1] != e[1]:
                t = (yy - s[1]) / (e[1] - s[1])
                xs.append(round(s[0] + t * (e[0] - s[0])))
        out[yy] = sorted(xs)
    return out


def frame_facts(font0, font2):
    """The 卤 of this font is an open frame: near its bottom the outline crosses the height
    at the two walls only, in 𠨄 as in the standalone 卤 of plane0 and of the large font. So
    the upper half of 𠨄 is the whole 卤; the line that closes the box in 𠨄 belongs to 冋."""
    with TTFont(ROOT / 'apps/guji-preview-grid/public/fonts/guji-large.ttf', recalcTimestamp=False) as large:
        out = {}
        for label, font, ch, index in (('𠨄 (plane2), the donor', font2, TOP_CHAR, 0), ('卤 (plane0), standalone', font0, '卤', 0), ('卤 (large), standalone', large, '卤', 0)):
            rec = contours(font, ch)[index]
            low = min(p[1] for p in _sample(rec)[0])
            out[label] = {'frame_contour': index, 'lowest_point': round(low, 1),
                          'crossings_at': {str(round(low + dy, 1)): crossings(rec, [low + dy])[low + dy] for dy in (10, 30, 60)}}
        return out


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
                    kind = None
                    if cp in SAME_TOP and cp in SAME_BOTTOM:
                        kind = '⺊ over a frame above, the three strokes of 𫶧 below'
                    elif cp in SAME_TOP:
                        kind = '⺊ over a frame, something else below or inside'
                    elif cp in SAME_BOTTOM:
                        kind = 'the three strokes of 𫶧 under something else'
                    out.append({'checkpoint': label, 'file': fname, 'font': font['font'], 'query': query, 'rank': rank, 'cp': cp,
                                'score': row['score'], 'ids_or_reading': note, 'same_form': False, 'class': kind})
        files.append({'checkpoint': label, 'file': f'docs/research/evidence/e71c/{fname}', 'tool_sha256': data['tool_sha256'],
                      'generated_at': data['generated_at'],
                      'queries': [{'name': q['name'], 'ink_box': q['ink_box'], 'path': q.get('path'), 'char': q.get('char'), 'font': q.get('font'),
                                   'sha256': q.get('sha256')} for q in data['queries']],
                      'fonts': [{'font': f['font'], 'sha256': f['sha256'], 'swept': f['swept']} for f in data['fonts']],
                      'review_sheets': len(data['review_sheets']) if isinstance(data['review_sheets'], list) else data['review_sheets']})
    return {'files': files, 'candidates': out}


def capture():
    if (OUT / 'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    registry = json.loads((ROOT / 'apps/guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    assert not any(g['cp'] == 'E71C' for g in registry['glyphs'])
    font_facts_ = [facts(ROOT / 'apps/guji-preview-grid/public/fonts' / n) for n in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')]
    assert not any(f['has_E71C'] for f in font_facts_)
    ids = ids_index()
    named = {ch: sorted(set(ids.get(ord(ch), []))) for ch in ('𠨄', '㐬', '𫶧', '𠧼', '𥹟', '卤', '巛', '𤽇')}
    with_cheun = sorted({f'U+{code:05X} {chr(code)} {s}' for code, ss in ids.items() for s in ss if '𫶧' in s})
    ids_facts = {
        'sources': [str(p.relative_to(ROOT)) for p in (ROOT / 'var/font-audit/0373/babelstone-ids.txt', ROOT / 'var/font-audit/0367/cjkvi-ids.txt')],
        'queries': {q: sorted({f'U+{code:05X} {chr(code)} {s}' for code, ss in ids.items() for s in ss if q in s}) for q in ('⿱卤𫶧', '卤𫶧', '卤巛')},
        'with_⿱卤': sorted({f'U+{code:05X} {chr(code)} {s}' for code, ss in ids.items() for s in ss if '⿱卤' in s}),
        'with_𫶧': with_cheun,
        'with_𫶧_and_卤_above': [x for x in with_cheun if '卤' in x.split(' ', 2)[2].split('𫶧')[0]],
        'named': named,
    }
    assert not any(ids_facts['queries'].values()) and not ids_facts['with_𫶧_and_卤_above']
    irg = json.loads((OUT / 'irg-lookup.json').read_text(encoding='utf-8'))
    location = json.loads((OUT / 'location.json').read_text(encoding='utf-8'))
    draft = ANNOTATION.read_text(encoding='utf-8')
    committed = committed_annotation(734, ROOT)
    sweeps = reviewed(ids)
    with TTFont(FONT0, recalcTimestamp=False) as font0, TTFont(FONT2, recalcTimestamp=False) as font2:
        hashes = verify_donors(font0, font2)
        _top, _bottom, _middle, inventory = pieces(font0, font2)
        rel = analogue(font2)
        glyph, _parts, _facts, layout, _rel, gap = build(font0, font2)
        rough = {'digest': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(), 'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                 'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax], 'part_distance_units': gap, 'layout': layout}
        frames = frame_facts(font0, font2)
    for label, f in frames.items():
        # the open frame: no crossing between the two walls, 10 units up from the lowest point
        near = f['crossings_at'][sorted(f['crossings_at'], key=float)[0]]
        assert len(near) == 4 and near[1] < (near[0] + near[-1]) / 2 < near[2], (label, near)
    write(OUT / 'audit.json', {
        'captured_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'page': 734, 'headword': '𠧼', 'headword_codepoint': 'U+209FC',
        'target': {'ids': IDS, 'top': f'{TOP_CHAR} U+{TOP_CP} (⿱卤冋): its 卤, three contours', 'bottom': f'{BOTTOM_CHAR} U+{BOTTOM_CP} (⿱亠𠫝): its 𫶧, three contours'},
        'unicode_status': 'independent-codepoint-not-confirmed',
        'transcription': {
            'station': ['【字彙補】古文粟字。註詳米部六畫。亦作〈卤下巛〉𥹟。'],
            'ctext': {'url': 'https://ctext.org/dictionary.pl?if=gb&char=%F0%A0%A7%BC', 'retrieved': '2026-11-27',
                      'response_file': 'docs/research/evidence/e71c/ctext-209FC.html', 'response_sha256': sha(OUT / 'ctext-209FC.html'),
                      'text': '《康熙字典·卜部》𠧼：《字彙補》古文粟字。註詳米部六畫。亦作〈卤下巛〉𥹟。',
                      'kaozheng_note': 'none on the page (no 謹按, no 考證)'},
            'reading': ('The entry prints a form after 亦作, one cell, directly under 作. Below the 卤 the woodblock has three strokes: 丿, 丨 and one that runs '
                        'into a long 乚: the 𫶧 of 㐬, not 巛 (three short 𡿨). The station and ctext describe it as 〈卤下巛〉, three characters in brackets.'),
            'user_decision': '「站方将该字写作〈卤下巛〉，不采用，应该是⿱卤𫶧」；部件：「取𠨄字的上半边为上侧部件，取㐬字的下半边为下侧部件」（2026-11-27）。',
            'draft': {'working_tree_line': next(l for l in draft.split('\n') if '〈卤下巛〉' in l),
                      'committed_line': next(l for l in committed.split('\n') if '〈卤下巛〉' in l),
                      'working_tree_descriptive_count': draft.count('〈卤下巛〉'), 'committed_descriptive_count': committed.count('〈卤下巛〉'),
                      'working_tree_has_E71C': draft.count(chr(CP)),
                      'note': 'The draft carries the station\'s description 〈卤下巛〉 where the form goes; the page is being proofread by the user. '
                              'After the insertion the description is replaced on disk by U+E71C and left for the proofreading batch.'},
            'raw_page': {'path': '/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0734.jpg', 'sha256': location['sha256'],
                         'size': location['size'], 'cell_xyxy': location['hits']['e71c']['xyxy'], 'template_match': location['hits']['e71c'],
                         'note': 'the form sits in the column of 作, directly under it; one small cell'},
        },
        'the_open_frame': {
            'measured': frames,
            'woodblock': 'on the user\'s screenshot the box of the 卤 closes with a line at the bottom, and the three strokes start from it',
            'font': ('this font writes 卤 as ⺊ over an open 冂 with 㐅 inside, standalone (plane0, large) and in 𠨄; '
                     'in 𠨄 the top line of 冋 happens to lie at the feet of the 卤, which makes the box look closed there'),
            'decision': ('the glyph follows the small font (user rule, 2026-11-26), and the user named the upper half of 𠨄 as the top: '
                         'so the 卤 of the glyph is the open one, three contours complete; told to the user as a visible difference from the woodblock'),
        },
        'donor_inventory': inventory,
        'layout_measured_on': rel,
        'rough_composition': rough,
        'fonts_before': font_facts_,
        'ids_search': ids_facts,
        'irg_lookup': irg,
        'site_record': site_record(),
        'shape_search': {'spec': 'docs/font-replenishment-spec.md §3.1 (v2)', 'tool': 'tools/fonts/guji_font_sweep.py',
                         'ruler': 'guji_pua_patch.norm_ink + chamfer, every mapped code point from U+2E80 up',
                         'checkpoint_A': 'planef only: the screenshot and the two donors, the top 5 of each; then all three deepened to their top 20',
                         'checkpoint_B': 'the rough composition: plane0, plane2 and planef, the top 20 of each; planef deepened to its top 40. '
                                         'Nothing was refined between the rough composition and this checkpoint; the rough composition is the frozen layout',
                         'reviewed': 'every listed candidate looked at enlarged (the sheets of the sweep tool at 380 px) and described part by part',
                         'limitation': 'Ranking plus review of the listed candidates; not proof that no same-form glyph exists anywhere, and unmapped glyphs, GSUB and format-14 alternates are not swept.',
                         'files': sweeps['files'], 'candidates': sweeps['candidates'], 'result': '未发现同形字'},
        'user_rule': '2026-11-26：不应该追求与截图字形绝对相似，而是应该与小字字体的风格保持一致。',
        'allocation': {'slot': 'E71C', 'note': 'E701 and E704-E71B occupied; E702 and E703 reserved for diagnostics; E71C is the first free slot.'},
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
    recipe = json.loads((ROOT / 'tools/fonts/sources/e71c-songti-v1.json').read_text(encoding='utf-8'))
    registry = json.loads((ROOT / 'apps/guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    entry = next(g for g in registry['glyphs'] if g['cp'] == 'E71C')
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
        for label in ('internal-donor-hash', 'external-donor-hash', 'analogue-hash', 'frozen-outline'):
            bad = copy.deepcopy(recipe)
            if label == 'internal-donor-hash':
                bad['donor_glyph_sha256'][BOTTOM_CP] = '0' * 64
            elif label == 'external-donor-hash':
                bad['external_donors'][0]['glyph_sha256'][TOP_CP] = '0' * 64
            elif label == 'analogue-hash':
                bad['external_donors'][0]['glyph_sha256'][ANALOG_CP] = '0' * 64
            else:
                bad['approved_glyph']['coordinates'][0][0] += 7
            try:
                build_compose(after, bad)
            except ValueError:
                rejected.append(label)
            else:
                raise ValueError(f'Corrupt {label} was accepted')
        rebuilt, parts, _inventory, layout, rel, gap = build(after, font2)
        if rebuilt.compile(after['glyf']) != glyph.compile(after['glyf']):
            raise ValueError('The generator does not rebuild the production glyph')
        if gap < MIN_PART_GAP or layout != recipe['verification']['layout'] or rel != recipe['verification']['measured_on']:
            raise ValueError('The parts are too close, or the layout is not the frozen one')
        # The 𫶧 stands where the font keeps it under a box: measured again on the production glyph.
        t, b = parts
        if abs((t['bounds'][1] - b['bounds'][3]) - rel['clearance_under_the_box'] * t['transform'][0]) > 0.5:
            raise ValueError('The 𫶧 is not as far under the 卤 as in the analogue')
        probe = part_probe(CP, FONT0.read_bytes(), after, recipe)
        if probe['iou_whole_vs_union'] < PROBE['union_iou_from'] or max(probe['part_pixels_not_in_whole_ratio']) > PROBE['part_pixels_missing_up_to'] \
                or probe['whole_pixels_outside_parts'] > 0.01 * probe['whole_px']:
            raise ValueError(f'The glyph is not the union of its parts: {probe}')
        controls = {}
        for role in ('上部', '下部'):
            alone = part_probe(CP, FONT0.read_bytes(), after, recipe, drop=role)
            controls[role] = {'whole_pixels_outside_this_part': alone['whole_pixels_outside_parts'],
                              'share_of_the_glyph': round(alone['part_px'][0] / probe['whole_px'], 4)}
            if alone['whole_pixels_outside_parts'] < 0.15 * probe['whole_px']:
                raise ValueError(f'The probe would not notice the loss of {role}')
        result = {
            'glyph': {'name': name, 'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                      'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax], 'hmtx': list(after['hmtx'][name]),
                      'vmtx': list(after['vmtx'][name]), 'compiled_sha256': hashlib.sha256(glyph.compile(after['glyf'])).hexdigest()},
            'taken': recipe['verification']['taken'], 'layout': layout, 'measured_on': rel,
            'part_boxes': {p['role']: [round(v, 2) for v in p['bounds']] for p in parts},
            'part_distance_units': gap, 'part_probe': probe, 'probe_controls': controls,
            'rebuild_matches_production': True, 'corruption_rejected': rejected,
        }
    others = []
    for old in audit['fonts_before'][1:]:
        current = facts(repo_path(old['path']))
        assert not current['has_E71C']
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
                             'working_tree_has_E71C': draft.count(chr(CP)), 'working_tree_descriptive_left': draft.count('〈卤下巛〉'),
                             'baseline': audit['transcription']['draft']},
              'rollback': audit['rollback']}
    if record_path.exists():
        commits = json.loads(record_path.read_text(encoding='utf-8')).get('git_commits')
        if commits:
            record['git_commits'] = commits
    write(record_path, record)
    print(json.dumps({'contours': result['glyph']['contours'], 'points': result['glyph']['points'], 'bbox': result['glyph']['bbox'],
                      'distance': result['part_distance_units'], 'probe_iou': result['part_probe']['iou_whole_vs_union'],
                      'missing': result['part_probe']['part_pixels_not_in_whole'],
                      'controls': {c: s['share_of_the_glyph'] for c, s in result['probe_controls'].items()},
                      'rejected': result['corruption_rejected']}, ensure_ascii=False, indent=1))
    print('final font', final['sha256'][:12], final['bytes'], 'cmap', final['cmap'], 'glyphOrder', final['glyph_order'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    args = parser.parse_args()
    capture() if args.capture else verify()
