#!/usr/bin/env python3
"""Capture the baseline or verify the recorded insertion and donor recipes of U+E71A ⿳⺊日上
and U+E71B ⿳⺊日𠀁.

--capture writes audit.json before anything is written; verify() runs after both slots are
in the font and checks both insertions against it. It refuses to overwrite the audit.

Two forms the woodblock of @733 prints under 作 in the 𠧢 entry; the station and ctext
print them as the headword 𠧢 itself and as 𡥣 (⿳⺊日子), which the user rejected. Each is
the top and middle of 𡥣 over the bottom of 𫵁 (上) or 𤓳 (𠀁). The same-form search of
spec v2 (docs/font-replenishment-spec.md §3.1) ran at both checkpoints and found nothing.

Besides the usual checks verify() compares the ink of each glyph with the ink of its parts
rendered alone: every pixel of every part has to be in the glyph. That is the check v1 of
E719 lacked, when a contour of the 文 was dropped and nothing counted it.
"""
import argparse
import copy
import hashlib
import json
import sqlite3
import subprocess
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.svgLib.path import parse_path
from fontTools.ttLib import TTFont

from guji_bu_ri_stack_components import (ROOT, FONT0, FONT2, SLOTS, TOP_CHAR, TOP_CP, TOP, MIN_PART_GAP, VERSION,
                                         asset, build, make_recipe, pieces, recipe_path, scratch_with, take, verify_donors)
from guji_pua_patch import build_compose, verify_addition
from guji_songti_components import contours, moved

OUT = ROOT / 'docs/research/evidence/e71a-e71b'
LOCAL = ROOT / 'var/font-audit/0733-e71a-e71b'
ANNOTATION = ROOT / 'kangxi-gold/annotations/0733.gj'
CRAWL_DB = ROOT / 'var/crawl/kangxi-crawl.sqlite3'
REPORT = 'docs/research/2026-11-26-U+E71A·U+E71B⿳⺊日上·⿳⺊日𠀁补录报告.md'
# Raw page 733: the ink of each target cell, read off the page at the template hit (xyxy).
CELLS = {'E71A': [710, 844, 752, 891], 'E71B': [719, 1188, 747, 1243]}
# What the review made of every planef candidate (no IDS exists there; eye readings on the
# review sheets and on grid sheets at 210 to 380 px), and of the few encoded code points the
# local IDS snapshot does not list.
PLANEF_NOTES = {
    # checkpoint A, the screenshot of ⿳⺊日上
    'U+F13CF': '篆书（冂形框内多道竖笔）', 'U+F195D': '篆书（盘形，上有十字）', 'U+F5A2C': '实心符号（山形带钩）', 'U+F13CE': '篆书（框内两笔）',
    'U+F4FEF': '古文（枝上有环）', 'U+F3A59': '篆书（火旁一类）', 'U+F943B': '篆书（框内存曲笔）', 'U+F3A58': '篆书（火旁一类）',
    'U+F59D3': '实心符号（山形）', 'U+F4B70': '篆书', 'U+F1482': '篆书（草一类）', 'U+FC501': '古文（枝叶形）',
    'U+F180E': '篆书（至一类）', 'U+F5587': '篆书（网形）', 'U+F3BFF': '篆书（盡一类）', 'U+F4DFC': '篆书（垦一类）',
    'U+F4EA1': '篆书（畫一类）', 'U+F2D50': '实心符号（山形）', 'U+F5687': '实心符号（山形）', 'U+F520F': '篆书（虜一类）',
    # checkpoint A, the screenshot of ⿳⺊日𠀁
    'U+F566E': '古文（上卜、田中有叉、下为凵）', 'U+F5119': '古文（密笔）', 'U+FC6B1': '实心三角形', 'U+FC606': '实心符号（钩与菱形）',
    'U+F3274': '古文符号（山形下三道弧）',
    # checkpoint A, the donor 𡥣
    'U+F8DE5': '𡥣 的同形（⿳⺊日子，下从子）', 'U+F0880': '事一类', 'U+F7E3A': '⿳⺊冖子一类', 'U+FC9DB': '⿳⺊二子一类',
    'U+FCA11': '⿳⺊幺幺子一类', 'U+F2689': '事一类', 'U+FC56B': '符号（叉形）', 'U+F103F': '实心冠形', 'U+F7134': '拿一类',
    'U+F1434': '符号（山与横）', 'U+FC6BC': '粗线（⺌下田）', 'U+F7321': '⿱⺊韋一类', 'U+F76D0': '⿳⺊爫子一类',
    'U+FC50A': '实心符号', 'U+F76F3': '⿱⺊革一类', 'U+F6DA1': '寧一类', 'U+F1ADB': '聿一类', 'U+F9541': '章一类',
    'U+F4AA8': '毌一类', 'U+F00D3': '幕一类',
    # checkpoint A, the donor 𫵁
    'U+FCA6B': '𫵁 的同形（⿱𫩠上，上部是龸口，不是⺊日）', 'U+F0274': '堂一类（人字头）', 'U+FCC41': '拳一类', 'U+FCF63': '⿱⺊宜一类',
    'U+FCCB5': '掌一类',
    # checkpoint A, the donor 𤓳
    'U+F99BE': '𤓳 的同形（⿱爫𠀁）', 'U+F6843': '爫下龴一类', 'U+F164A': '爰一类', 'U+F1864': '实心（目形带卷）',
    # checkpoint B, the rough ⿳⺊日上
    'U+F80A7': '皇', 'U+F6D0E': '度', 'U+F6A65': '卑虫', 'U+F8C24': '東', 'U+F6AC4': '寔', 'U+F2169': '亶一类', 'U+F1FD1': '亶',
    'U+F0094': '亶一类', 'U+F1169': '寔一类', 'U+F69F9': '皇', 'U+F6F0D': '壹', 'U+FC711': '实心冠形下加点',
    'U+F3080': '古文（左⺊、右带钩的竖与上形，左右并立）', 'U+F0A5D': '𡹗一类（⿱罒正）', 'U+F01C7': '𡹖一类', 'U+F5FF0': '𡾇一类',
    'U+F3CA4': '篆书', 'U+F4A8D': '古文（⿰⺊书一类，左右并立）', 'U+F130A': '寔一类', 'U+F2C5A': '室一类',
    'U+F837F': '宀一类（宀下两点与工）', 'U+F1236': '𡬉一类（⿱實土）', 'U+F79F3': '塞', 'U+F94F9': '实心圆下王', 'U+F04B3': '室',
    'U+FCA26': '宴', 'U+F908B': '宐一类（宀下上形）', 'U+F9AA6': '東', 'U+F3B31': '篆书（畾一类）', 'U+F09E5': '寔',
    'U+F6052': '长下一类（⿱長至）', 'U+F3031': '篆书', 'U+FC9D6': '傳', 'U+F6036': '樹', 'U+F300C': '实心（回下而）',
    'U+F0F89': '篆书', 'U+F3B38': '篆书', 'U+F868D': '寔', 'U+F02F9': '𡾑一类', 'U+F1514': '塞',
    # checkpoint B, the rough ⿳⺊日𠀁
    'U+F868B': '專', 'U+F9370': '旉', 'U+F5202': '古文（嶼一类）', 'U+F3C5E': '篆书', 'U+F3C68': '篆书', 'U+F6628': '旉',
    'U+F4D32': '篆书', 'U+F9363': '古文', 'U+F512B': '篆书', 'U+F49AA': '篆书（車一类）', 'U+F2FB9': '实心符号（冠形）',
    'U+F1040': '实心冠形', 'U+F3291': '篆书', 'U+F3C65': '篆书', 'U+F3C4B': '篆书', 'U+F32D8': '篆书', 'U+F3C5F': '篆书',
    'U+F4D39': '篆书', 'U+F97C0': '篆书（亼一类）', 'U+F32D1': '篆书', 'U+F49DF': '古文（鹽一类）', 'U+F4B8F': '篆书',
    'U+F457E': '篆书（讚一类）', 'U+F3987': '篆书', 'U+F2CF3': '实心圆', 'U+F461E': '篆书', 'U+F5660': '篆书', 'U+F54C1': '篆书',
    'U+F52BC': '篆书', 'U+F3B95': '古文（⿰口癶一类）', 'U+F4BBB': '篆书', 'U+F4641': '篆书', 'U+F42CE': '篆书',
    'U+F70C7': '専、旉一类', 'U+F551C': '篆书', 'U+F3613': '古文（⿰目龹一类）', 'U+F4D33': '篆书（⿰目喜一类）',
    # encoded, but not in the IDS snapshot
    'U+FE52': '小型句点（.）', 'U+FF0E': '全角句点（.）',
}
SAME_TOP = {'U+F8DE5', 'U+F7E3A', 'U+FC9DB', 'U+FCA11', 'U+FC6BC', 'U+F7321', 'U+F76D0', 'U+F76F3', 'U+FCF63', 'U+F908B', 'U+F3080', 'U+F4A8D'}
SWEEPS = [('A', 'shape-sweep-A.json'), ('A donor deepened', 'shape-sweep-A-donor20.json'),
          ('B', 'shape-sweep-B.json'), ('B planef deepened', 'shape-sweep-B-planef40.json')]
# Ink probe: every pixel of every part must be in the glyph. Rendering at 220 px on an
# alphabetic baseline at (44, 400); ink is darker than 128.
PROBE = {'size_px': 220, 'origin_xy': [44, 400], 'union_iou_from': 0.995, 'part_pixels_missing_up_to': 0.002}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def facts(path):
    path = Path(path)
    with TTFont(path, recalcTimestamp=False) as font:
        cmap = font.getBestCmap()
        return {'path': str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path), 'sha256': sha(path),
                'bytes': path.stat().st_size, 'cmap': len(cmap), 'glyph_order': len(font.getGlyphOrder()),
                'has_E71A': 0xE71A in cmap, 'has_E71B': 0xE71B in cmap,
                'gsub_features': ([r.FeatureTag for r in font['GSUB'].table.FeatureList.FeatureRecord] if 'GSUB' in font else [])}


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
    row = db.execute('SELECT record_json FROM entries WHERE codepoint=?', (str(0x209E2),)).fetchone()   # a decimal string
    db.close()
    rec = json.loads(row[0])
    return {'codepoint': 'U+209E2', 'unicode': rec['unicode'], 'pua_other': rec['pua_other'],
            'tongwen_edition': rec.get('tongwen_edition'), 'wuying_edition': rec.get('wuying_edition'),
            'text_paragraphs': rec['text_paragraphs']}


def reviewed(ids):
    """The candidates of the sweep files with what the review made of each."""
    out, files = [], []
    for label, fname in SWEEPS:
        data = json.loads((OUT / fname).read_text())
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
                                'class': 'same top ⺊ or ⺊日 (or 宀), something else below; or ⺊ beside something else' if cp in SAME_TOP else None})
        files.append({'checkpoint': label, 'file': f'docs/research/evidence/e71a-e71b/{fname}', 'tool_sha256': data['tool_sha256'],
                      'generated_at': data['generated_at'],
                      'queries': [{'name': q['name'], 'ink_box': q['ink_box'], 'path': q.get('path'), 'sha256': q.get('sha256')} for q in data['queries']],
                      'fonts': [{'font': f['font'], 'sha256': f['sha256'], 'swept': f['swept']} for f in data['fonts']],
                      'review_sheets': len(data['review_sheets']) if isinstance(data['review_sheets'], list) else data['review_sheets']})
    return {'files': files, 'candidates': out}


def capture():
    if (OUT / 'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    LOCAL.mkdir(parents=True, exist_ok=True)
    registry = json.loads((ROOT / 'guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    assert not any(g['cp'] in ('E71A', 'E71B') for g in registry['glyphs'])
    font_facts = [facts(ROOT / 'guji-preview-grid/public/fonts' / n) for n in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')]
    assert not any(f['has_E71A'] or f['has_E71B'] for f in font_facts)
    ids = ids_index()
    with_ids = {ch: sorted(set(ids.get(ord(ch), []))) for ch in ('𡥣', '𫵁', '𤓳', '𠧢', '𠀁', '𫩠', '上', '子', '爫')}
    ids_facts = {
        'sources': [str(p.relative_to(ROOT)) for p in (ROOT / 'var/font-audit/0373/babelstone-ids.txt', ROOT / 'var/font-audit/0367/cjkvi-ids.txt')],
        'queries': {q: sorted({f'U+{code:05X} {chr(code)} {s}' for code, ss in ids.items() for s in ss if q in s}) for q in ('⿳⺊日上', '⿳⺊日𠀁', '⺊日上', '⺊日𠀁')},
        'with_⿳⺊日': sorted({f'U+{code:05X} {chr(code)} {s}' for code, ss in ids.items() for s in ss if '⿳⺊日' in s}),
        'with_𠀁': sorted({f'U+{code:05X} {chr(code)} {s}' for code, ss in ids.items() for s in ss if '𠀁' in s and code != 0x20001}),
        'named': with_ids,
    }
    assert not any(ids_facts['queries'].values())
    irg = json.loads((OUT / 'irg-lookup.json').read_text())
    location = json.loads((OUT / 'location.json').read_text())
    draft = ANNOTATION.read_text(encoding='utf-8')
    committed = subprocess.check_output(['git', 'show', 'HEAD:kangxi-gold/annotations/0733.gj'], cwd=ROOT).decode('utf-8')
    sweeps = reviewed(ids)
    write(OUT / 'audit.json', {
        'captured_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'page': 733, 'headword': '𠧢', 'headword_codepoint': 'U+209E2',
        'targets': {f'U+{cp:04X}': {'ids': s['ids'], 'top_and_middle': f'{TOP_CHAR} U+{TOP_CP} (⺊ and 日)',
                                   'bottom': f"{s['bottom_char']} U+{s['bottom_cp']} ({s['part']})"} for cp, s in SLOTS.items()},
        'unicode_status': 'independent-codepoint-not-confirmed',
        'transcription': {
            'station': ['【玉篇】古文專字。註詳寸部八畫。', '【韻寶】作𠧢。', '【說文長箋】作𡥣。𠧢字原刻下从上。𡥣字原刻下从𠀁。'],
            'ctext': {'url': 'https://ctext.org/dictionary.pl?if=gb&char=%F0%A0%A7%A2', 'retrieved': '2026-11-26',
                      'response_file': 'docs/research/evidence/e71a-e71b/ctext-209E2.html', 'response_sha256': sha(OUT / 'ctext-209E2.html'),
                      'text': '《康熙字典·卜部·六》𠧢：《玉篇》古文專字。註詳寸部八畫。《韻寶》作𠧢。《說文長箋》作𡥣。𠧢字原刻下从上。𡥣字原刻下从𠀁。',
                      'kaozheng_note': 'none on the page (no 謹按, no 考證)'},
            'reading': ('The entry says twice what the original prints: the form after 作 in 【韻寶】 is carved with 上 below, '
                        'the form after 作 in 【說文長箋】 with 𠀁 below. The station and ctext print the first as 𠧢 itself and the '
                        'second as 𡥣, whose bottom is 子. The forms are ⿳⺊日上 and ⿳⺊日𠀁: the ⺊ and 日 of 𡥣 over 上 and over 𠀁.'),
            'user_decision': '站方将A用𠧢字代替、将B用𡥣代替是错误做法，不采纳站方（2026-11-26）。',
            'draft': {'working_tree_line': next(l for l in draft.split('\n') if '作A。' in l),
                      'committed_line': next(l for l in committed.split('\n') if '𠧢字原刻' in l),
                      'note': ('The working tree carries the letters A and B where the forms go, twice each (the text and the // comment); '
                               'HEAD still has the station\'s 𠧢 and 𡥣. The page is being proofread by the user.'),
                      'differs_from_head': draft != committed},
            'raw_page': {'path': '/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0733.jpg', 'sha256': location['sha256'],
                         'size': location['size'], 'cells_xyxy': CELLS, 'template_match': location['hits'],
                         'note': 'each form sits in the column of 作, directly under it: A under the 作 of 【韻寶】, B under the 作 of 【說文長箋】; one small cell each'},
        },
        'distinction': ('No IDS in the local CHISE snapshot contains ⿳⺊日上 or ⿳⺊日𠀁. Of the encoded characters with ⿳⺊日 on top '
                        'none has 上 or 𠀁 below (𠧫 夊, 𠧻, 𢂦 巾, 𩐃 韭, U+315BB 𡉀, 𡥣 子 …), and of those with 𠀁 none has ⺊日 above. '
                        '𫵁 ⿱𫩠上 shares the bottom 上, but its top is 𫩠 ⿱龸口, the top of 嘗 and 堂.'),
        'near_neighbours': [
            {'char': '𡥣', 'cp': 'U+21963', 'ids': with_ids['𡥣'], 'why_not_target': '子 below; what the station and ctext print for the second form; the top and middle donor'},
            {'char': '𠧢', 'cp': 'U+209E2', 'ids': with_ids['𠧢'], 'why_not_target': 'the headword itself; what the station and ctext print for the first form'},
            {'char': '𫵁', 'cp': 'U+2BD41', 'ids': with_ids['𫵁'], 'why_not_target': '𫩠 (龸口) on top, not ⺊日; the bottom donor for 上; planef holds its same form at U+FCA6B'},
            {'char': '𤓳', 'cp': 'U+244F3', 'ids': with_ids['𤓳'], 'why_not_target': '爫 on top; the bottom donor for 𠀁; planef holds its same form at U+F99BE'},
        ],
        'site_record': site_record(),
        'irg_lookup': irg,
        'source': {f'U+{cp:04X}': {'screenshot': str(asset(cp, 'original').relative_to(ROOT)), 'screenshot_sha256': sha(asset(cp, 'original')),
                               'mask': str(asset(cp, 'mask').relative_to(ROOT)), 'mask_sha256': sha(asset(cp, 'mask')),
                               'mask_method': 'grayscale < 128; connected ink components smaller than 8 pixels dropped'} for cp in SLOTS},
        'fonts_before': font_facts,
        'ids_search': ids_facts,
        'shape_search': {'spec': 'docs/font-replenishment-spec.md §3.1 (v2)', 'tool': 'tools/dataset/guji_font_sweep.py',
                         'ruler': 'guji_pua_patch.norm_ink + chamfer, every mapped code point from U+2E80 up',
                         'checkpoint_A': 'planef only: the two screenshots and the three donors, the top 5 of each; then the first screenshot and the donor 𡥣 deepened to their top 20',
                         'checkpoint_B': 'the two rough compositions: plane0, plane2 and planef, the top 20 of each; planef deepened to its top 40. Nothing was refined between the rough composition and this checkpoint; the rough composition is the frozen layout',
                         'reviewed': 'every listed candidate looked at enlarged (the sheets of the sweep tool at 380 px for checkpoint A; grid sheets at 210 px for checkpoint B) and described part by part',
                         'limitation': 'Ranking plus review of the listed candidates; not proof that no same-form glyph exists anywhere, and unmapped glyphs, GSUB and format-14 alternates are not swept.',
                         'files': sweeps['files'], 'candidates': sweeps['candidates'], 'result': '未发现同形字',
                         'note': ('planef holds same-form glyphs of the three donors (𡥣 at U+F8DE5, 𫵁 at U+FCA6B, 𤓳 at U+F99BE), all of them other characters; '
                                  'the nearest listed forms with the same top are ⿳⺊日巾 U+220A6 and ⿳⺊日子 itself')},
        'user_rule': '2026-11-26：不应该追求与截图字形绝对相似，而是应该与小字字体的风格保持一致。Every part keeps its native size.',
        'allocation': {'slots': ['E71A', 'E71B'], 'note': 'E701 and E704-E719 occupied; E702 and E703 reserved for diagnostics; E71A and E71B are the first free slots.'},
        'rollback': {'git_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git', 'rev-parse', 'HEAD:guji-preview-grid/public/fonts/guji-plane0.ttf'], cwd=ROOT, text=True).strip()},
    })
    print(f'Captured identity, raw page location, fonts, {len(sweeps["candidates"])} reviewed candidates and the draft state')


# --- verification -------------------------------------------------------------------------------------------------

def _ink(font_bytes, cp):
    size, (ox, oy) = PROBE['size_px'], PROBE['origin_xy']
    image = Image.new('L', (size * 2, size * 2), 255)
    ImageDraw.Draw(image).text((ox, oy), chr(cp), font=ImageFont.truetype(BytesIO(font_bytes), size), fill=0, anchor='ls')
    return np.asarray(image) < 128


def _glyph_from_path(d, font0):
    pen = TTGlyphPen(None)
    parse_path(d, pen)
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    return glyph


def part_probe(cp, font_bytes, font0, recipe, drop=None):
    """Ink of the glyph against the ink of its parts from the frozen component paths, rendered
    alone at the same origin. drop names a part to leave out of the union (a control)."""
    parts = [p for p in recipe['components'] if drop is None or drop not in p['role']]
    glyphs = [(0xE702 + i, _glyph_from_path(p['path'], font0)) for i, p in enumerate(parts)]
    scratch = scratch_with(glyphs)
    whole = _ink(font_bytes, cp)
    inks = [_ink(scratch, code) for code, _g in glyphs]
    union = np.logical_or.reduce(inks)
    inter = int((whole & union).sum())
    return {'parts_in_the_union': [p['role'] for p in parts],
            'whole_px': int(whole.sum()), 'part_px': [int(a.sum()) for a in inks],
            'iou_whole_vs_union': round(inter / max(1, int((whole | union).sum())), 4),
            'part_pixels_not_in_whole': [int((a & ~whole).sum()) for a in inks],
            'part_pixels_not_in_whole_ratio': [round(int((a & ~whole).sum()) / max(1, int(a.sum())), 5) for a in inks],
            'whole_pixels_outside_parts': int((whole & ~union).sum())}


def verify():
    audit = json.loads((OUT / 'audit.json').read_text())
    base = audit['fonts_before'][0]['sha256']
    before0 = ROOT / f'var/unencoded/kangxi-unencoded/font-backups/guji-plane0.ttf.{base}.ttf'
    if sha(before0) != base:
        raise ValueError('Backup hash differs from the captured baseline')
    registry = json.loads((ROOT / 'guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    entries = {cp: next(g for g in registry['glyphs'] if g['cp'] == f'{cp:04X}') for cp in SLOTS}
    after1_sha = entries[0xE71B]['history'][-1]['results'][0]['sha256_before']
    after1 = ROOT / f'var/unencoded/kangxi-unencoded/font-backups/guji-plane0.ttf.{after1_sha}.ttf'
    if sha(after1) != after1_sha:
        raise ValueError('The backup taken before the second insertion is not the font as it was after the first')
    results = {}
    with TTFont(before0, recalcTimestamp=False) as first, TTFont(after1, recalcTimestamp=False) as middle, \
            TTFont(FONT0, recalcTimestamp=False) as after, TTFont(FONT2, recalcTimestamp=False) as font2:
        verify_addition(first, middle, 0xE71A)
        verify_addition(middle, after, 0xE71B)
        hashes = verify_donors(font2, json.loads(recipe_path(0xE71A).read_text())['external_donors'][0]['glyph_sha256'])
        for cp in SLOTS:
            recipe = json.loads(recipe_path(cp).read_text(encoding='utf-8'))
            if make_recipe(after, font2, cp, hashes) != recipe:
                raise ValueError(f'U+{cp:04X}: the frozen recipe does not reproduce from the native donors')
            built = build_compose(after, recipe)
            name = after.getBestCmap()[cp]
            glyph = after['glyf'][name]
            if built.compile(after['glyf']) != glyph.compile(after['glyf']):
                raise ValueError(f'U+{cp:04X}: the production outline differs from the frozen recipe')
            for tag, expected in recipe['metrics'].items():
                if list(after[tag][name]) != expected:
                    raise ValueError(f'U+{cp:04X}: {tag} differs from the recipe')
            rejected = []
            for label in ('donor-hash', 'frozen-outline'):
                bad = copy.deepcopy(recipe)
                if label == 'donor-hash':
                    bad['external_donors'][0]['glyph_sha256'][TOP_CP] = '0' * 64
                else:
                    bad['approved_glyph']['coordinates'][0][0] += 7
                try:
                    build_compose(after, bad)
                except ValueError:
                    rejected.append(label)
                else:
                    raise ValueError(f'Corrupt {label} was accepted')
            glyph, parts, _inventory, layout, gap = build(after, font2, cp)
            if gap < MIN_PART_GAP:
                raise ValueError(f'U+{cp:04X}: the parts overlap ({gap:.2f})')
            ends = list(glyph.endPtsOfContours)
            probe = part_probe(cp, FONT0.read_bytes(), after, recipe)
            if probe['iou_whole_vs_union'] < PROBE['union_iou_from'] or max(probe['part_pixels_not_in_whole_ratio']) > PROBE['part_pixels_missing_up_to'] \
                    or probe['whole_pixels_outside_parts'] > 0.01 * probe['whole_px']:
                raise ValueError(f'U+{cp:04X}: the glyph is not the union of its parts: {probe}')
            # The probe must notice a part that is gone: each part alone against the glyph.
            controls = {}
            for role in ('上部与中部', '下部'):
                alone = part_probe(cp, FONT0.read_bytes(), after, recipe, drop=role)
                controls[role] = {'whole_pixels_outside_this_part': alone['whole_pixels_outside_parts'],
                                  'share_of_the_glyph': round(alone['part_px'][0] / probe['whole_px'], 4)}
                if alone['whole_pixels_outside_parts'] < 0.15 * probe['whole_px']:
                    raise ValueError(f'U+{cp:04X}: the probe would not notice the loss of {role}')
            results[f'U+{cp:04X}'] = {
                'glyph': {'name': name, 'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                          'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax], 'hmtx': list(after['hmtx'][name]),
                          'vmtx': list(after['vmtx'][name]), 'compiled_sha256': hashlib.sha256(glyph.compile(after['glyf'])).hexdigest()},
                'taken': recipe['verification']['taken'], 'layout': recipe['verification']['layout'],
                'part_boxes': {p['role']: [round(v, 2) for v in p['bounds']] for p in parts},
                'part_distance_units': gap, 'part_probe': probe, 'probe_controls': controls,
                'rebuild_matches_production': True, 'corruption_rejected': rejected,
            }
        others = []
        for old in audit['fonts_before'][1:]:
            current = facts(ROOT / old['path'])
            assert not current['has_E71A'] and not current['has_E71B']
            current['unchanged_since_baseline'] = current['sha256'] == old['sha256']
            if not old['path'].endswith('guji-large.ttf'):
                assert current['unchanged_since_baseline'], f"{old['path']} changed"
            others.append(current)
    # Each entry keeps the hash as it was after its own insertion; the two insertions join up
    # (the hash after E71A is the hash before E71B) and the second ends at the font as it is.
    first, second = (entries[cp]['history'][-1]['results'][0] for cp in SLOTS)
    for cp, entry in entries.items():
        last = entry['history'][-1]
        if entry['version'] != VERSION or len(entry['history']) != 1 or last['operation'] != 'insert' or last['version'] != VERSION \
                or last['results'][0]['source'] != entry['source'] or entry['sha256_after'][FONT0.name] != sha(FONT0):
            raise ValueError(f'U+{cp:04X}: the registry does not record its insertion as it happened')
    if first['sha256_after'] != second['sha256_before'] or second['sha256_after'] != sha(FONT0) \
            or first['sha256_before'] != audit['fonts_before'][0]['sha256']:
        raise ValueError('The two recorded insertions do not join up from the audited font to the font as it is')
    for g in registry['glyphs']:
        if str(FONT0.relative_to(ROOT)) in g['fonts'] and g['sha256_after'][FONT0.name] != sha(FONT0):
            raise ValueError(f'stale plane0 hash on {g["cp"]}')
    final = facts(FONT0)
    if final['cmap'] != audit['fonts_before'][0]['cmap'] + 2 or final['glyph_order'] != audit['fonts_before'][0]['glyph_order'] + 2:
        raise ValueError('cmap or glyphOrder did not grow by exactly two')
    draft = ANNOTATION.read_text(encoding='utf-8')
    record_path = OUT / 'patch-verification.json'
    record = {'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
              'operations': {f'U+{cp:04X}': entries[cp]['history'][-1] for cp in SLOTS},
              'font_before': audit['fonts_before'][0], 'font_after_first_insertion': facts(after1), 'final_font': final,
              'insertions': results, 'other_fonts': others,
              'all_previous_glyphs_and_metrics_unchanged': True, 'registry_shared_hashes_match': True,
              'annotation': {'path': str(ANNOTATION.relative_to(ROOT)), 'working_tree_sha256': sha(ANNOTATION),
                             'working_tree_has_E71A': draft.count(chr(0xE71A)), 'working_tree_has_E71B': draft.count(chr(0xE71B)),
                             'still_the_letters': {'A': draft.count('作A。'), 'B': draft.count('作B。')}},
              'rollback': audit['rollback']}
    if record_path.exists():
        commits = json.loads(record_path.read_text()).get('git_commits')
        if commits:
            record['git_commits'] = commits
    write(record_path, record)
    print(json.dumps({k: {'contours': v['glyph']['contours'], 'points': v['glyph']['points'], 'distance': v['part_distance_units'],
                          'probe_iou': v['part_probe']['iou_whole_vs_union'], 'missing': v['part_probe']['part_pixels_not_in_whole'],
                          'controls': {c: s['share_of_the_glyph'] for c, s in v['probe_controls'].items()}} for k, v in results.items()},
                     ensure_ascii=False, indent=1))
    print('final font', final['sha256'][:12], final['bytes'], 'cmap', final['cmap'], 'glyphOrder', final['glyph_order'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    args = parser.parse_args()
    capture() if args.capture else verify()
