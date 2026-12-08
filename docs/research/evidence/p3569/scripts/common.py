# -*- coding: utf-8 -*-
"""Shared table of this event: one descriptive form on draft page 3569.

    from common import T, OCC, REPO, EVID, FIG, TOP, BOTTOM, HEAD, sha_file, load
The station wrote the form as 〈TOP下BOTTOM〉 in the 瓥 entry of the draft (「【字彙補】與㼖同。此字諸本不同，展轉淆誤。字彙作㼖，
奇字韻韻會補作〈㼌下䖵〉，劉子政集作瓥，王逸楚辭章句作瓥。…」). TOP is 㼌 U+3F0C, which CHISE reads as ⿰瓜瓜 (two 瓜 side by side),
BOTTOM is 䖵 U+45B5 (⿰虫虫). The scan and encoded-comparison.png show ⿱㼌䖵 in this cell.
The local IDS index and its fallback table have no direct match. One related form is the headword,
瓥 U+74E5 = ⿱⿰瓜豕䖵. U+E742 is the next project slot after U+E741 of page 3209.
The constants for the printed form, its parts, and the headword are checked against their code points."""
import hashlib
import json
import sys
from pathlib import Path

REPO = Path('/Users/jwj/workspace/guji-ocr')
EVID = REPO / 'docs/research/evidence/p3569'
FIG = REPO / 'docs/research/figures/p3569'
FONTS = REPO / 'apps/guji-preview-grid/public/fonts'
SOURCES = REPO / 'tools/fonts/sources'
BATCH = REPO / 'docs/research/evidence/2026-12-04-descriptive-chars-font'
PREV = BATCH                                              # the scripts whose functions are imported (forms.py, build_glyphs.py …)
SMALL = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')
ALL_FONTS = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')
TARGET_FONT = 'guji-plane0.ttf'
REGISTRY = REPO / 'apps/guji-preview-grid/src/pua-registry.json'
PAGE_IMAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages_original/07.午集/07_0057_R.jpg')     # tools/dataset/scan_source.resolve_source(3569, source='original')
SITE_IMAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/3569.jpg')
SCRATCH = Path('/tmp/dc-3569')

GUA, CHONG, SHI = '\u74DC', '\u8C1B', '\u8C55'            # U+74DC 瓜, U+8C1B 虫, U+8C55 豕 (all BMP)
TOP, BOTTOM = '\u3F0C', '\u45B5'                           # U+3F0C (CHISE ⿰瓜瓜), U+45B5 (⿰虫虫)
TB, LR = '\u2FF1', '\u2FF0'                                # U+2FF1: one part above another; U+2FF0: side by side
HEAD = '\u74E5'                                            # U+74E5 瓥, the headword of the entry (武英殿版 page 3569, 7th character)
L_OPEN, L_CLOSE, XIA = '\u3008', '\u3009', '\u4E0B'        # 〈 〉 and 下 of the station's description
SLOT = 0xE742
IDS = TB + TOP + BOTTOM
T = dict(key='p3569-0', page=3569, cat='D', ids=IDS, code=f'U+{SLOT:X}', cp=SLOT, name=f'e{SLOT & 0xFFF:03x}',
         token=L_OPEN + TOP + XIA + BOTTOM + L_CLOSE, token_one_line=L_OPEN + TOP + XIA + BOTTOM + L_CLOSE, parts=[TOP, BOTTOM],
         headword=HEAD, headword_cp=f'U+{ord(HEAD):X}', headword_ids=TB + LR + GUA + SHI + BOTTOM,            # the index's IDS of 瓥 (the raw CHISE line also has an enclosing form)
         site_para='【字彙補】與' + '\u3F16' + '同。此字諸本不同，展轉淆誤。字彙作' + '\u3F16' + '，奇字韻韻會補作' + L_OPEN + TOP + XIA + BOTTOM + L_CLOSE + '，劉子政集作' + HEAD + '，王逸',
         gj='datasets/kangxi-gold/annotations/3569.gj', history='datasets/kangxi-gold/edit-history/3569.jsonl',
         recipe=f'tools/fonts/sources/e{SLOT & 0xFFF:03x}-songti-v1.json', scan_original=f'tools/fonts/sources/e{SLOT & 0xFFF:03x}-scan-original.png',
         scan_mask=f'tools/fonts/sources/e{SLOT & 0xFFF:03x}-scan-mask.png')
# the headword of the entry as printed: large, under a circled 增, at the top of band 7 (the detector's large rows 0-3 there are the circle and the character)
HEADWORD_POSITION = dict(band=7, detector_rows=[0, 1, 2, 3], large_rows=[2, 3], ink_box_y=[921, 1069],
                          note='the headword is printed large at the top of the leftmost band; the circled 增 above it takes the small rows 0-1, the character the rows 2-3')
# the descriptive form on the page: where it stands in the draft (0-based line, 0-based column of 「〈」) and what would replace it
OCC = [dict(n=1, line0=43, column0=7, text=T['token'], spans_two_lines=False, new=chr(SLOT), reading='奇字韻韻會補作 [the form]',
            band=7, minor='left', row=11)]        # on the page: band 7 counting the bands from the right at 0 (the leftmost), its left minor column, the 12th cell from the top
EVENT_NAME = 'script.descriptive-chars'
# every character of the table written as code points as well, so that a look-alike literal cannot slip in
assert (ord(TOP), ord(BOTTOM), ord(HEAD), ord(GUA), ord(CHONG), ord(SHI)) == (0x3F0C, 0x45B5, 0x74E5, 0x74DC, 0x8C1B, 0x8C55)
assert (ord(TB), ord(LR), ord(L_OPEN), ord(L_CLOSE), ord(XIA)) == (0x2FF1, 0x2FF0, 0x3008, 0x3009, 0x4E0B) and SLOT == 0xE742 and T['name'] == 'e742'
assert [f'U+{ord(c):04X}' for c in T['ids']] == ['U+2FF1', 'U+3F0C', 'U+45B5'] and [f'U+{ord(c):04X}' for c in T['token']] == ['U+3008', 'U+3F0C', 'U+4E0B', 'U+45B5', 'U+3009']
assert [f'U+{ord(c):04X}' for c in T['headword_ids']] == ['U+2FF1', 'U+2FF0', 'U+74DC', 'U+8C55', 'U+45B5'] and (OCC[0]['line0'], OCC[0]['column0']) == (43, 7) and (OCC[0]['band'], OCC[0]['minor'], OCC[0]['row']) == (7, 'left', 11)
assert HEADWORD_POSITION['band'] == 7 and HEADWORD_POSITION['large_rows'] == [2, 3] and HEADWORD_POSITION['ink_box_y'] == [921, 1069]


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(rec):
    return json.loads((EVID / rec).read_text(encoding='utf-8'))


def add_paths():
    for p in (str(REPO / 'tools/fonts'), str(REPO), str(BATCH / 'scripts')):
        if p not in sys.path:
            sys.path.insert(0, p)
