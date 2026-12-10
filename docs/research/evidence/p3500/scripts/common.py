# -*- coding: utf-8 -*-
"""Shared table of this event: one descriptive form on page 3500, a character that Unicode encodes.

    from common import T, OCC, REPO, EVID, FIG, sha_file, load
The station wrote the form as 〈王任〉 in the last line of the 珽 entry of the draft (「【集韻】或作珵。毛氏曰：俗作〈王任〉，誤。」).
The form is ⿰王任, and Unicode has it: U+2DE46 (CHISE IDS in the index and in the fallback table, the latter written with the jade form of the radical; Unihan radical 96,
6 strokes, 10 in all). That makes it a B-class page of the 2026-12-03 survey (encoded, and the small font guji-plane2.ttf already
maps the code point): the draft's descriptive form is replaced by the code point; no font is written, the registry and the cache
stamps are not touched, and the same-form search of spec v2 §3.1 (required before a write) does not apply.
Whether the print's cell and the font's glyph are the same form is checked in identity.py, not assumed here.
Every character outside the Basic Multilingual Plane is written as an escape and asserted."""
import hashlib
import json
import sys
from pathlib import Path

REPO = Path('/Users/jwj/workspace/guji-ocr')
EVID = REPO / 'docs/research/evidence/p3500'
FIG = REPO / 'docs/research/figures/p3500'
FONTS = REPO / 'apps/guji-preview-grid/public/fonts'
SMALL = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')
ALL_FONTS = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')
TARGET_FONT = 'guji-plane2.ttf'                      # the small font that carries the standard code points beyond the BMP
REGISTRY = REPO / 'apps/guji-preview-grid/src/pua-registry.json'      # read only: to state that this event does not enter it
PAGE_IMAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages_original/07.午集/07_0022_L.jpg')
SITE_IMAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/3500.jpg')
SCRATCH = Path('/tmp/dc-3500')

HEAD = '\u73FD'            # U+73FD (BMP): 珽, the headword of the entry (武英殿版 page 3500, 5th character)
CHENG = '\u73F5'           # U+73F5 (BMP): 珵, the character whose vulgar form the target is said to be
LEFT = '\u738B'            # U+738B (BMP): 王, the left part
RIGHT = '\u4EFB'            # U+4EFB (BMP): 任, the right part
CODE = 0x2DE46                                                 # the encoded character: IDS ⿰王任
CH = chr(CODE)
SLOT_TEXT = f'U+{CODE:X}'
T = dict(key='p3500-0', page=3500, cat='B', ids='⿰' + LEFT + RIGHT, code=SLOT_TEXT, cp=CODE, name='p3500',
         token='〈' + LEFT + RIGHT + '〉', token_one_line='〈' + LEFT + RIGHT + '〉', donors=[LEFT, RIGHT],
         headword=HEAD, headword_cp=f'U+{ord(HEAD):X}', vulgar_of=CHENG,
         site_para='【集韻】或作' + CHENG + '。毛氏曰：俗作〈' + LEFT + RIGHT + '〉，誤。',
         gj='datasets/kangxi-gold/annotations/3500.gj', history='datasets/kangxi-gold/edit-history/3500.jsonl')
# the descriptive form on the page: where it stands in the draft (0-based line, 0-based column of 「〈」) and what replaces it
OCC = [dict(n=1, line0=28, column0=8, text='〈' + LEFT + RIGHT + '〉', spans_two_lines=False, new=CH, reading='毛氏曰：俗作 [the form]，誤',
            band=4, minor='left', row=7)]        # on the page: band 4 counting the bands from the right at 0, the left minor column, the 8th cell from the top
EVENT_NAME = 'script.descriptive-chars'
# every character of the table written as code points as well, so that a look-alike literal cannot slip in
assert CODE == 0x2DE46 and ord(CH) == CODE and ord(HEAD) == 0x73FD and ord(CHENG) == 0x73F5 and ord(LEFT) == 0x738B and ord(RIGHT) == 0x4EFB
assert [f'U+{ord(c):04X}' for c in T['ids']] == ['U+2FF0', 'U+738B', 'U+4EFB'] and [f'U+{ord(c):04X}' for c in T['token']] == ['U+3008', 'U+738B', 'U+4EFB', 'U+3009']
assert [f'U+{ord(c):04X}' for c in OCC[0]['text']] == ['U+3008', 'U+738B', 'U+4EFB', 'U+3009'] and OCC[0]['new'] == CH and len(OCC) == 1
assert (OCC[0]['band'], OCC[0]['minor'], OCC[0]['row']) == (4, 'left', 7) and (OCC[0]['line0'], OCC[0]['column0']) == (28, 8)
assert [f'U+{ord(c):04X}' for c in T['site_para']] == ['U+3010', 'U+96C6', 'U+97FB', 'U+3011', 'U+6216', 'U+4F5C', 'U+73F5', 'U+3002', 'U+6BDB', 'U+6C0F', 'U+66F0', 'U+FF1A', 'U+4FD7', 'U+4F5C',
                                                        'U+3008', 'U+738B', 'U+4EFB', 'U+3009', 'U+FF0C', 'U+8AA4', 'U+3002']


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(rec):
    return json.loads((EVID / rec).read_text(encoding='utf-8'))


def add_paths():
    for p in (str(REPO / 'tools/fonts'), str(REPO), str(REPO / 'docs/research/evidence/2026-12-04-descriptive-chars-font/scripts')):
        if p not in sys.path:
            sys.path.insert(0, p)
