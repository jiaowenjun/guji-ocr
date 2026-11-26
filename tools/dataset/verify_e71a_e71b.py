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

--revision 1 is the history of the two insertions. --revision 2 (the default) covers the
replacement of the first form by its second revision: the user asked for the 上 under 日 to
be raised towards it (2026-11-26). The 上 keeps its size and moves up until its top edge is
where the top of 子 is in 𡥣; the top and middle do not move, and the base of the whole rises
with the 上. --capture writes audit-v2.json while v1 is still in production; verify_v2()
checks the replacement, and with two band probes that the ink moved as described.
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
from guji_pua_patch import build_compose, verify_addition, verify_replacement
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
        hashes = verify_donors(font2, json.loads(recipe_path(0xE71A, VERSION).read_text())['external_donors'][0]['glyph_sha256'])
        for cp in SLOTS:
            recipe = json.loads(recipe_path(cp, VERSION).read_text(encoding='utf-8'))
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


# --- revision 2 of E71A: the bottom raised towards 日 ------------------------------------------------------------

REVISION = 2
SUFFIX = '-v2'
RECIPES = {v: ROOT / f'tools/dataset/font-sources/e71a-songti-v{v}.json' for v in (1, REVISION)}
SWEEPS_V2 = [('B v2', 'shape-sweep-B-e71a-v2.json'), ('B v2 planef deepened', 'shape-sweep-B-e71a-v2-planef40.json')]
# What the review made of the planef candidates that the v1 lists did not hold (eye readings on
# the review sheets); the other listed code points carry their v1 readings, in the same fonts.
NOTES_V2 = {
    # plane0, no IDS in the local snapshot
    'U+2FA5': '里（康熙部首形的字形：田下土，竖贯通）', 'U+2F8D': '虫（康熙部首形的字形）',
    # planef, the top 20
    'U+F04C0': '⺊带左点、下两道横与王（没有方框）', 'U+F8CFA': '堂一类（尚字头、冖、下王）',
    'U+F8FF9': '望一类（左臣形竖框、右竖钩、下王）', 'U+F9106': '寠一类（宀、下两个带钩的部件与王）',
    'U+F907D': '⿳⺊日王一类：上是⺊与日，下是两道通长的横加竖，不是上',
    'U+F2B4D': '堂一类（尚字头、内存两竖的方框、下王）', 'U+FCBCD': '⿱朿王一类（朿下王）', 'U+F5A18': '虞',
    'U+F71E1': '皇一类（撇、方框、下四横一竖）', 'U+F16DB': '𠦝一类（⺊带左短竖、内两横的方框、底横右端带钩）',
    'U+F0B32': '𠦝一类（上下各十、中日）', 'U+F0542': '左右结构（左长撇与方框、右方框内人形）', 'U+F180D': '实心符号（钩与叉，下有横）',
    # planef, ranks 21 to 40
    'U+F1599': '突一类（穴下八字）', 'U+F2135': '戈一类（上下两个口形，斜钩与撇）', 'U+F0E5C': '止一类（左带钩的竖、右两竖、底横）',
    'U+F2877': '齒一类（上框内人形，下凵内存止）', 'U+F830E': '密笔（左竖、右两口下一虫）', 'U+F049D': '龕一类（人字头下一横与龍的左半）',
    'U+F1B1A': '寠一类（宀下带钩的两笔与王）', 'U+FC86E': '塞', 'U+FCBCC': '埶一类（⺊带左点、八、下土）', 'U+F051C': '室',
    'U+F6EEC': '窐一类（穴下密笔与王）', 'U+F109E': '实心符号（三竖一横，带钩）', 'U+FC9D4': '望一类（左竖框、右竖钩、下王）',
    'U+F0BA9': '尚字头下两道横与王', 'U+F1693': '亀一类（框内存曲笔）', 'U+F1658': '龕一类', 'U+F5C59': '臣一类（竖框内存短横）',
    'U+F66A0': '⺊带左点、下两道横与王（没有方框）', 'U+F20FB': '壺一类（士、两个小口、亚）', 'U+F1C05': '齧一类（上㓞下齒）',
    'U+FC84E': '⺊带左点、下两道横与王（没有方框）', 'U+F025F': '竄一类（宀下密笔与木）',
}
# Band probes, on the same 220 px rendering as the part probe: ink inside windows given in glyph
# units, derived from the frozen bounds of the bottom part in v1 and in v2.
BAND = {'inset_units': 5.0, 'absent_up_to_px2': 2, 'present_from_px2': 20, 'whole_ink_ratio': [0.97, 1.03]}


def ink_probe(font_bytes, cp, window):
    """Ink inside a window given in glyph units, and in the whole glyph, on a rendering
    anchored on a known baseline."""
    size, (ox, oy) = PROBE['size_px'], PROBE['origin_xy']
    s = size / 1024
    image = Image.new('L', (size * 2, size * 2), 255)
    ImageDraw.Draw(image).text((ox, oy), chr(cp), font=ImageFont.truetype(BytesIO(font_bytes), size), fill=0, anchor='ls')
    px = (round(ox + window[0] * s), round(oy - window[3] * s), round(ox + window[2] * s), round(oy - window[1] * s))
    ink = np.asarray(image) < 128
    return {'window_glyph_units': [round(v, 2) for v in window], 'window_px': list(px),
            'ink_px2': int(ink[px[1]:px[3], px[0]:px[2]].sum()), 'whole_ink_px': int(ink.sum())}


def part_boxes(version):
    return [c['bounds'] for c in json.loads(RECIPES[version].read_text(encoding='utf-8'))['components']]


def band_windows():
    """Two windows in glyph units, from the frozen bounds of the two parts. The first lies
    under 日 where v1 was empty and v2 has the top of 上; the second lies between the base 上
    has in v1 and the one it has in v2, where v1 had the base of 上 and v2 has nothing."""
    top, bottom = part_boxes(REVISION)
    _old_top, old_bottom = part_boxes(1)
    i = BAND['inset_units']
    x0, x1 = min(top[0], bottom[0]) + i, max(top[2], bottom[2]) - i
    return {'under_日': [x0, old_bottom[3] + i, x1, top[1] - i], 'above_the_base_上_has_in_v2': [x0, old_bottom[1] + i, x1, bottom[1] - i]}


def bands_separate(before, after):
    """v1 empty and v2 inked under 日; v1 inked and v2 empty above the base of v2."""
    (k1, k2), w1, w2 = before.keys(), BAND['absent_up_to_px2'], BAND['present_from_px2']
    return (before[k1]['ink_px2'] <= w1 and after[k1]['ink_px2'] >= w2
            and after[k2]['ink_px2'] <= w1 and before[k2]['ink_px2'] >= w2
            and BAND['whole_ink_ratio'][0] <= after[k1]['whole_ink_px'] / before[k1]['whole_ink_px'] <= BAND['whole_ink_ratio'][1])


def reviewed_v2(fname, ids):
    """The candidates of one v2 sweep file with what the review made of each. E71A itself sits
    in plane0 as v1: the same two parts, the 上 where the donor keeps it."""
    data = json.loads((OUT / fname).read_text(encoding='utf-8'))
    out = []
    for font in data['fonts']:
        for query, rows in font['top'].items():
            for rank, row in enumerate(rows, 1):
                cp = row['cp']
                if cp == 'U+E71A':
                    note, kind = 'E71A 本字位的旧版（v1）：同样的两个部件，上在供体自己的位置上（被替换的对象）', 'the slot itself, previous revision'
                elif cp == 'U+E71B':
                    note, kind = 'E71B：同批的另一字位，下部是 𠀁', 'the other slot of the same batch'
                else:
                    note = NOTES_V2.get(cp) or PLANEF_NOTES.get(cp)
                    if note is None:
                        note = '／'.join(dict.fromkeys(ids.get(int(cp[2:], 16), [])))
                    if not note:
                        raise ValueError(f'No IDS and no reading for {cp} ({fname})')
                    kind = 'same top ⺊日 (or ⺊, or 宀), something else below; or ⺊ beside something else' if cp in SAME_TOP else None
                out.append({'font': font['font'], 'query': query, 'rank': rank, 'cp': cp, 'score': row['score'],
                            'ids_or_reading': note, 'same_form': False, 'class': kind})
    return {'file': f'docs/research/evidence/e71a-e71b/{fname}', 'tool_sha256': data['tool_sha256'],
            'generated_at': data['generated_at'],
            'queries': [{'name': q['name'], 'ink_box': q['ink_box'], 'path': q.get('path'), 'sha256': q.get('sha256')} for q in data['queries']],
            'fonts': [{'font': f['font'], 'sha256': f['sha256'], 'swept': f['swept']} for f in data['fonts']],
            'review_sheets': len(data['review_sheets']) if isinstance(data['review_sheets'], list) else data['review_sheets'],
            'candidates': out}


def capture_v2():
    if (OUT / f'audit{SUFFIX}.json').exists():
        raise SystemExit(f'Baseline for v{REVISION} already captured; refusing to overwrite historical evidence')
    registry = json.loads((ROOT / 'guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    entry = next(g for g in registry['glyphs'] if g['cp'] == 'E71A')
    if entry['version'] != 1 or entry['history'][-1]['operation'] != 'insert':
        raise SystemExit(f'Expected E71A at registry version 1 (inserted once); found version {entry["version"]}')
    v1_recipe = json.loads(RECIPES[1].read_text(encoding='utf-8'))
    recipe = json.loads(RECIPES[REVISION].read_text(encoding='utf-8'))
    if recipe['revision'] != REVISION:
        raise ValueError('The frozen recipe is not a second revision')
    font_facts = [facts(ROOT / 'guji-preview-grid/public/fonts' / n) for n in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')]
    if font_facts[0]['sha256'] != entry['sha256_after']['guji-plane0.ttf']:
        raise ValueError('plane0 in the tree is not the version the registry records for E71A')
    with TTFont(FONT0, recalcTimestamp=False) as font0, TTFont(FONT2, recalcTimestamp=False) as font2:
        name = font0.getBestCmap()[0xE71A]
        v1_glyph_sha = hashlib.sha256(font0['glyf'][name].compile(font0['glyf'])).hexdigest()
        if v1_glyph_sha != v1_recipe['approved_glyph']['compiled_sha256']:
            raise ValueError('Production E71A is not the frozen v1 glyph')
        hashes = verify_donors(font2, recipe['external_donors'][0]['glyph_sha256'])
        if make_recipe(font0, font2, 0xE71A, hashes) != recipe:
            raise ValueError('The frozen v2 recipe does not reproduce from the native donors')
        glyph, parts, _inventory, layout, gap = build(font0, font2, 0xE71A)
        v2_sha = hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest()
        if v2_sha != recipe['approved_glyph']['compiled_sha256']:
            raise ValueError('The built glyph is not the frozen v2 glyph')
        if gap < MIN_PART_GAP:
            raise ValueError(f'The parts overlap ({gap:.2f})')
    windows = band_windows()
    v1_bytes, v2_bytes = FONT0.read_bytes(), scratch_with([(0xE71A, glyph)])
    before = {k: ink_probe(v1_bytes, 0xE71A, w) for k, w in windows.items()}
    after = {k: ink_probe(v2_bytes, 0xE71A, w) for k, w in windows.items()}
    if not bands_separate(before, after):
        raise ValueError(f'The band probes do not separate v1 from v2: v1 {before}, v2 {after}')
    ids = ids_index()
    sweeps = {'checkpoint_B_v2': reviewed_v2(SWEEPS_V2[0][1], ids), 'checkpoint_B_v2_planef_deepened': reviewed_v2(SWEEPS_V2[1][1], ids)}
    n_new = len({c['cp'] for s in sweeps.values() for c in s['candidates']})
    summaries = [{k: v for k, v in s.items() if k != 'candidates'} for s in sweeps.values()]
    draft = ANNOTATION.read_text(encoding='utf-8')
    committed = subprocess.check_output(['git', 'show', 'HEAD:kangxi-gold/annotations/0733.gj'], cwd=ROOT).decode('utf-8')
    top_v1, bottom_v1 = part_boxes(1)
    top_v2, bottom_v2 = part_boxes(REVISION)
    if top_v1 != top_v2 or abs((bottom_v2[3] - bottom_v2[1]) - (bottom_v1[3] - bottom_v1[1])) > 0.01 \
            or abs(bottom_v2[0] - bottom_v1[0]) > 0.01 or abs(bottom_v2[2] - bottom_v1[2]) > 0.01:
        raise ValueError('v2 does not keep the top and middle, or moves anything but the place of the bottom')
    write(OUT / f'audit{SUFFIX}.json', {
        'captured_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'revision': {'from': 1, 'to': REVISION, 'operation': 'replace', 'codepoint_unchanged': 'E71A'},
        'page': 733, 'headword': '𠧢', 'headword_codepoint': 'U+209E2', 'target_ids': '⿳⺊日上',
        'why': {
            'reported_by_user': '2026-11-26：「A 把 上 抬高贴近日」',
            'v1': (f'v1 kept the 上 where its donor 𫵁 keeps it: {top_v1[1] - bottom_v1[3]:.2f} units between the bottom of 日 and the top of the 上 '
                   f'(the precise distance between the outlines {v1_recipe["verification"]["measured_min_component_distance_units"]:.0f}), the base of the whole on the line.'),
            'fix': (f'v{REVISION} moves the 上 up at its own size until its top edge is where the top of 子 is in 𡥣: '
                    f'{layout["bottom_raised_by"]} native units, {layout["bottom_raised_by"] * recipe["verification"]["layout"]["common"][0]:.2f} in the glyph. '
                    'The top and middle do not move. The base of the whole rises with the 上.'),
            'consequence': (f'The glyph is {top_v2[3] - bottom_v2[1]:.0f} units tall instead of {top_v1[3] - bottom_v1[1]:.0f}: its top stays at {top_v2[3]:.0f} like its neighbours\', '
                            f'its bottom is now at {bottom_v2[1]:.0f} where comparable stacked glyphs go down to about -120. Stated in the report of this revision and shown in revision-v1-v2-e71a.png.'),
        },
        'v1_in_production': {'glyph_sha256': v1_glyph_sha, 'recipe': str(RECIPES[1].relative_to(ROOT)), 'contours': v1_recipe['approved_glyph']['number_of_contours']},
        'v2_planned': {'glyph_sha256': v2_sha, 'recipe': str(RECIPES[REVISION].relative_to(ROOT)),
                       'top_and_middle_box': [round(v, 2) for v in top_v2], 'bottom_box_v1': [round(v, 2) for v in bottom_v1],
                       'bottom_box_v2': [round(v, 2) for v in bottom_v2],
                       'under_日_v1_units': round(top_v1[1] - bottom_v1[3], 2), 'under_日_v2_units': round(top_v2[1] - bottom_v2[3], 2),
                       'raised_native_units': layout['bottom_raised_by'], 'raised_glyph_units': round(layout['bottom_raised_by'] * recipe['verification']['layout']['common'][0], 2),
                       'min_component_distance_units': round(gap, 2), 'layout': layout},
        'band_probes': {'rule': 'ink inside two windows in glyph units on a 220 px rendering anchored on a known baseline: under 日 (empty in v1, the top of the 上 in v2) '
                                'and above the base the 上 has in v2 (the base of the 上 in v1, empty in v2); the whole ink stays the same within 3 %',
                        **BAND, 'windows': windows, 'v1': before, 'v2_scratch': after},
        'fonts_before': font_facts,
        'shape_search': {'spec': 'docs/font-replenishment-spec.md §3.1 (v2)', 'tool': 'tools/dataset/guji_font_sweep.py',
                         'checkpoint_A': 'not repeated: its queries (the two screenshots and the three donors) did not change since v1; see audit.json',
                         'checkpoint_B': f'repeated with the v{REVISION} composition as the query: docs/research/evidence/e71a-e71b/rough-e71a{SUFFIX}.png; '
                                         'plane0, plane2 and planef, the top 20 of each; planef deepened to its top 40',
                         'reviewed': 'every candidate new to the v2 lists rendered next to the query and described part by part; the other listed code points are the ones read on the v1 sheets, '
                                     'in the same fonts (plane0 differs from the v1 sweep only by the E71B insertion, which the patcher checked glyph for glyph), so those readings carry over',
                         'limitation': 'Ranking plus review of the listed candidates; not proof that no same-form glyph exists anywhere, and unmapped glyphs, GSUB and format-14 alternates are not swept.',
                         'files': summaries, 'candidates': sweeps['checkpoint_B_v2']['candidates'] + sweeps['checkpoint_B_v2_planef_deepened']['candidates'],
                         'unique_code_points': n_new, 'result': '未发现同形字',
                         'note': 'E71A itself is listed from plane0: its v1, the same two parts with the 上 where the donor keeps it'},
        'identity_and_transcription': 'unchanged since audit.json (target IDS, station substitution rejected by the user, IDS search, IRG lookup)',
        'annotation': {'path': str(ANNOTATION.relative_to(ROOT)), 'working_tree_sha256': sha(ANNOTATION),
                       'working_tree_E71A_count': draft.count(chr(0xE71A)), 'working_tree_E71B_count': draft.count(chr(0xE71B)),
                       'committed_E71A_count': committed.count(chr(0xE71A)), 'committed_has_station_forms': '𠧢字原刻' in committed,
                       'note': 'The working tree carries the user\'s proofreading of the page, with E71A and E71B in place of the placeholders; it is not committed yet. '
                               'Nothing in the page changes with this revision: the code point stays E71A, only its glyph changes.'},
        'user_rule': '2026-11-26：不应该追求与截图字形绝对相似，而是应该与小字字体的风格保持一致。Every part keeps its native size; the 上 is moved, not stretched.',
        'rollback': {'git_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git', 'rev-parse', 'HEAD:guji-preview-grid/public/fonts/guji-plane0.ttf'], cwd=ROOT, text=True).strip()},
    })
    print(f'Captured the v1 baseline for the replacement: {n_new} listed code points; bands v1 '
          f'{ {k: v["ink_px2"] for k, v in before.items()} } px2, v2 { {k: v["ink_px2"] for k, v in after.items()} } px2')


def verify_v2():
    audit = json.loads((OUT / f'audit{SUFFIX}.json').read_text(encoding='utf-8'))
    recipe = json.loads(RECIPES[REVISION].read_text(encoding='utf-8'))
    baseline = audit['fonts_before'][0]
    backup = ROOT / f"var/unencoded/kangxi-unencoded/font-backups/guji-plane0.ttf.{baseline['sha256']}.ttf"
    if sha(backup) != baseline['sha256']:
        raise ValueError('Backup hash differs from the captured v1 baseline')
    windows = {k: tuple(w) for k, w in audit['band_probes']['windows'].items()}
    results = {}
    with TTFont(backup, recalcTimestamp=False) as before, TTFont(FONT0, recalcTimestamp=False) as after, \
            TTFont(FONT2, recalcTimestamp=False) as font2:
        verify_replacement(before, after, 0xE71A)
        hashes = verify_donors(font2, recipe['external_donors'][0]['glyph_sha256'])
        for cp, version in ((0xE71A, REVISION), (0xE71B, 1)):
            frozen = json.loads(recipe_path(cp, version).read_text(encoding='utf-8'))
            if frozen['revision'] != version or make_recipe(after, font2, cp, hashes) != frozen:
                raise ValueError(f'U+{cp:04X}: the frozen recipe does not reproduce from the native donors')
            built = build_compose(after, frozen)
            name = after.getBestCmap()[cp]
            glyph = after['glyf'][name]
            if built.compile(after['glyf']) != glyph.compile(after['glyf']):
                raise ValueError(f'U+{cp:04X}: the production outline differs from the frozen recipe')
            for tag, expected in frozen['metrics'].items():
                if list(after[tag][name]) != expected:
                    raise ValueError(f'U+{cp:04X}: {tag} differs from the recipe')
            rejected = []
            for label in ('donor-hash', 'frozen-outline'):
                bad = copy.deepcopy(frozen)
                if label == 'donor-hash':
                    bad['external_donors'][0]['glyph_sha256'][TOP_CP] = '0' * 64
                else:
                    bad['approved_glyph']['coordinates'][0][0] += 7
                try:
                    build_compose(after, bad)
                except ValueError:
                    rejected.append(label)
                else:
                    raise ValueError(f'U+{cp:04X}: corrupt {label} was accepted')
            glyph, parts, _inventory, layout, gap = build(after, font2, cp)
            if gap < MIN_PART_GAP:
                raise ValueError(f'U+{cp:04X}: the parts overlap ({gap:.2f})')
            probe = part_probe(cp, FONT0.read_bytes(), after, frozen)
            if probe['iou_whole_vs_union'] < PROBE['union_iou_from'] or max(probe['part_pixels_not_in_whole_ratio']) > PROBE['part_pixels_missing_up_to'] \
                    or probe['whole_pixels_outside_parts'] > 0.01 * probe['whole_px']:
                raise ValueError(f'U+{cp:04X}: the glyph is not the union of its parts: {probe}')
            controls = {}
            for role in ('上部与中部', '下部'):
                alone = part_probe(cp, FONT0.read_bytes(), after, frozen, drop=role)
                controls[role] = {'whole_pixels_outside_this_part': alone['whole_pixels_outside_parts'],
                                  'share_of_the_glyph': round(alone['part_px'][0] / probe['whole_px'], 4)}
                if alone['whole_pixels_outside_parts'] < 0.15 * probe['whole_px']:
                    raise ValueError(f'U+{cp:04X}: the probe would not notice the loss of {role}')
            results[f'U+{cp:04X}'] = {
                'glyph': {'name': name, 'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                          'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax], 'hmtx': list(after['hmtx'][name]),
                          'vmtx': list(after['vmtx'][name]), 'compiled_sha256': hashlib.sha256(glyph.compile(after['glyf'])).hexdigest()},
                'revision': version, 'recipe': str(recipe_path(cp, version).relative_to(ROOT)),
                'taken': frozen['verification']['taken'], 'layout': frozen['verification']['layout'],
                'part_boxes': {p['role']: [round(v, 2) for v in p['bounds']] for p in parts},
                'part_distance_units': gap, 'part_probe': probe, 'probe_controls': controls,
                'rebuild_matches_production': True, 'corruption_rejected': rejected,
            }
        # Where the 上 stands: its top edge as far under 日 as the top of 子 is in 𡥣, and it rose
        # by that much and no more (same height, same width, top and middle where they were).
        layout = recipe['verification']['layout']
        top, bottom = part_boxes(REVISION)
        old_top, old_bottom = part_boxes(1)
        scale = layout['common'][0]
        under = top[1] - bottom[3]
        raised = bottom[3] - old_bottom[3]
        expected = layout['clearance_the_top_donor_keeps'] * scale
        if not layout.get('raised') or abs(under - expected) > 0.5 or abs(raised - layout['bottom_raised_by'] * scale) > 0.5:
            raise ValueError(f'The 上 is not where revision 2 puts it: under 日 {under:.2f} (expected {expected:.2f}), raised {raised:.2f}')
        if old_top != top or abs((bottom[3] - bottom[1]) - (old_bottom[3] - old_bottom[1])) > 0.01 or abs(bottom[0] - old_bottom[0]) > 0.01 or abs(bottom[2] - old_bottom[2]) > 0.01:
            raise ValueError('The top and middle moved, or the 上 changed height or width')
    # The bands, in the windows fixed before the replacement: v1 empty and v2 inked under 日,
    # the other way round above the base of v2.
    was = {k: ink_probe(backup.read_bytes(), 0xE71A, w) for k, w in windows.items()}
    now = {k: ink_probe(FONT0.read_bytes(), 0xE71A, w) for k, w in windows.items()}
    if not bands_separate(was, now):
        raise ValueError(f'Band probes: v1 {was}, production {now}')
    others = []
    for old in audit['fonts_before'][1:]:
        current = facts(ROOT / old['path'])
        assert not current['has_E71A'] and not current['has_E71B']
        current['unchanged_since_baseline'] = current['sha256'] == old['sha256']
        if not old['path'].endswith('guji-large.ttf'):
            assert current['unchanged_since_baseline'], f"{old['path']} changed during the replacement"
        others.append(current)
    registry = json.loads((ROOT / 'guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    entries = {cp: next(g for g in registry['glyphs'] if g['cp'] == f'{cp:04X}') for cp in SLOTS}
    first, last = entries[0xE71A]['history']
    if (entries[0xE71A]['version'] != REVISION or len(entries[0xE71A]['history']) != 2 or first['operation'] != 'insert' or first['version'] != 1
            or last['operation'] != 'replace' or last['version'] != REVISION
            or last['results'][0]['sha256_before'] != baseline['sha256'] or last['results'][0]['sha256_after'] != sha(FONT0)
            or last['results'][0]['source'] != entries[0xE71A]['source'] or str(RECIPES[REVISION].relative_to(ROOT)) != entries[0xE71A]['source']
            or entries[0xE71A]['font_versions']['guji-plane0.ttf'] != REVISION
            or not last['cache_version'].endswith('-e719-2-e71a-2-e71b-1')):
        raise ValueError('The registry does not record this replacement as it happened')
    other = entries[0xE71B]
    if (other['version'] != 1 or len(other['history']) != 1 or other['history'][0]['operation'] != 'insert'
            or other['history'][0]['results'][0]['sha256_before'] != first['results'][0]['sha256_after']
            or other['history'][0]['results'][0]['sha256_after'] != baseline['sha256'] or other['font_versions']['guji-plane0.ttf'] != 1
            or str(recipe_path(0xE71B, 1).relative_to(ROOT)) != other['source']):
        raise ValueError('The record of E71B, or the chain of the two insertions, is not intact')
    for g in registry['glyphs']:
        if str(FONT0.relative_to(ROOT)) in g['fonts'] and g['sha256_after'][FONT0.name] != sha(FONT0):
            raise ValueError(f'stale plane0 hash on {g["cp"]}')
    final = facts(FONT0)
    was_final = audit['fonts_before'][0]
    if (final['cmap'], final['glyph_order']) != (was_final['cmap'], was_final['glyph_order']):
        raise ValueError('cmap or glyphOrder changed')
    draft = ANNOTATION.read_text(encoding='utf-8')
    record_path = OUT / f'patch-verification{SUFFIX}.json'
    record = {'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
              'revision': REVISION, 'operation': last, 'final_font': final, 'final_glyphs': results,
              'replaced_glyph_sha256': audit['v1_in_production']['glyph_sha256'],
              'preserved_glyphs': baseline['glyph_order'], 'all_other_glyphs_and_metrics_unchanged': True,
              'cmap_and_glyph_order_unchanged': True, 'advance_unchanged': True,
              'the_上_where_revision_2_puts_it': {'under_日_units': round(under, 2), 'expected_units': round(expected, 2),
                                                  'raised_glyph_units': round(raised, 2), 'raised_native_units': layout['bottom_raised_by'],
                                                  'height_and_width_of_上_kept': True, 'top_and_middle_unchanged': True},
              'band_probes': {'windows': {k: list(w) for k, w in windows.items()},
                              'v1_backup_px2': {k: v['ink_px2'] for k, v in was.items()}, 'production_px2': {k: v['ink_px2'] for k, v in now.items()},
                              'whole_ink_px': {'v1': was['under_日']['whole_ink_px'], 'production': now['under_日']['whole_ink_px']}},
              'other_fonts': others, 'rebuild_matches_production': True, 'corruption_rejected': results[f'U+{0xE71A:04X}']['corruption_rejected'],
              'registry_shared_hashes_match': True, 'registry_history_intact': True,
              'annotation': {**audit['annotation'], 'working_tree_sha256': sha(ANNOTATION), 'changed_by_this_revision': False},
              'rollback': {'to_v1': {'backup': str(backup.relative_to(ROOT)), 'sha256': baseline['sha256']},
                           'git_head_before': audit['rollback']['git_head'], 'font_git_blob_before': audit['rollback']['font_git_blob']}}
    if record_path.exists():
        commits = json.loads(record_path.read_text(encoding='utf-8')).get('git_commits')
        if commits:
            record['git_commits'] = commits
    write(record_path, record)
    print(json.dumps({k: {'revision': v['revision'], 'contours': v['glyph']['contours'], 'points': v['glyph']['points'], 'bbox': v['glyph']['bbox'],
                          'distance': v['part_distance_units'], 'probe_iou': v['part_probe']['iou_whole_vs_union'],
                          'missing': v['part_probe']['part_pixels_not_in_whole'],
                          'controls': {c: s['share_of_the_glyph'] for c, s in v['probe_controls'].items()}} for k, v in results.items()},
                     ensure_ascii=False, indent=1))
    print(json.dumps({'under_日': record['the_上_where_revision_2_puts_it'], 'bands': record['band_probes']}, ensure_ascii=False))
    print('final font', final['sha256'][:12], final['bytes'], 'cmap', final['cmap'], 'glyphOrder', final['glyph_order'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    parser.add_argument('--revision', type=int, default=REVISION, choices=(1, REVISION))
    args = parser.parse_args()
    if args.revision == 1:
        capture() if args.capture else verify()
    else:
        capture_v2() if args.capture else verify_v2()
