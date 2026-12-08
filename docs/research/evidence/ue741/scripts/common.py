# -*- coding: utf-8 -*-
"""Shared table of this event: one target form, two occurrences on the page.

    from common import T, OCC, SPEC, REPO, EVID, FIG, SOURCES, FONTS, BATCH, PREV, sha_file, load
The target is the form the station wrote twice as 〈火\\U00022029〉 in the \\U00024229 entry of page 3209: ⿰火\\U00022029, not encoded (the CHISE snapshot
has no character of that IDS), so a project PUA slot. The slot is the next free one: the assistant took U+E741 (after U+E740 of 2026-12-07,
page order 3010, then 3209; page 3065 opened none — the vendor's code was adopted there). The glyph is built with the scripts of the
2026-12-04 batch (imported, not copied): component forms from the font's own compound characters, then the same condensing and fitting.
Every character outside the Basic Multilingual Plane is written as an escape and asserted; the characters that name other things of this
event (the headword, the right part, the near kin) are compared again with their sources in audit_pre.py."""
import hashlib
import json
import sys
from pathlib import Path

REPO = Path('/Users/jwj/workspace/guji-ocr')
EVID = REPO / 'docs/research/evidence/ue741'
FIG = REPO / 'docs/research/figures/ue741'
SOURCES = REPO / 'tools/fonts/sources'
FONTS = REPO / 'apps/guji-preview-grid/public/fonts'
BATCH = REPO / 'docs/research/evidence/2026-12-04-descriptive-chars-font'
PREV = BATCH                                              # the scripts whose functions are imported (forms.py, build_glyphs.py …)
SMALL = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')
ALL_FONTS = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')
TARGET_FONT = 'guji-plane0.ttf'
REGISTRY = REPO / 'apps/guji-preview-grid/src/pua-registry.json'
PAGE_IMAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages_original/06.巳集/06_0168_R.jpg')
SITE_IMAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/3209.jpg')
SCRATCH = Path('/tmp/dc-3209')                            # the search ran here; its records were copied into the event unchanged

RIGHT = '\U00022029'      # the right part: CHISE ⿱ + U+200B9 (the top component) + ⿸丆工; the station's own entry of it reads 「差古作 + the character itself」
HEAD = '\U00024229'       # the headword of the entry
ZHA = '\u3DE2'            # U+3DE2 (BMP): the entry's last words read 「it comes from the right part, written with the right part above 火」; the target is its vulgar side-by-side form
SLOT = 0xE741                                                # the event's short name is 'e' + the low three hex digits: e741
SITE_PARA = '《正字通》云：同〈火' + RIGHT + '〉，俗省。考說文古' + ZHA + '不作〈火' + RIGHT + '〉。'
T = dict(key='p3209-0', page=3209, cat='D', ids='⿰火' + RIGHT, code=f'U+{SLOT:X}', cp=SLOT, name=f'e{SLOT & 0xFFF:03x}',
         token_one_line='〈火' + RIGHT + '〉', token='〈火' + RIGHT + '〉',      # token: as the batch's build_glyphs.py names the descriptive form in the recipe
         donors=['火', RIGHT], headword=HEAD, headword_cp=f'U+{ord(HEAD):X}', headword_ids=None,
         site_para=SITE_PARA, gj='datasets/kangxi-gold/annotations/3209.gj', history='datasets/kangxi-gold/edit-history/3209.jsonl',
         recipe=f'tools/fonts/sources/e{SLOT & 0xFFF:03x}-songti-v1.json', scan_original=f'tools/fonts/sources/e{SLOT & 0xFFF:03x}-scan-original.png',
         scan_mask=f'tools/fonts/sources/e{SLOT & 0xFFF:03x}-scan-mask.png')
# the two descriptive forms of the page, in reading order: where each stands in the draft (0-based line, 0-based column of 「〈」)
# and what replaces it. The second one is cut by the draft's 26-character wrap, not by the print: the print's column ends at 㷢
# (right minor column of band 4) and the next column starts 不作 + the form (left minor column); the two draft lines stay two lines.
# Bands are counted from the right at 0; the headword is printed large in band 1 (small rows 10–11 of the band), the entry's text runs on
# through bands 2 and 3 to band 4. The cell boxes were measured by the assistant on the scan (x: the two minor columns' ink runs, y: between
# the ink of the characters above and below). ink_box is the extent of the kept mask (prep_crop.py), in page pixels, x1／y1 exclusive.
HEADWORD_POSITION = dict(band=1, large_rows=[10, 11], ink_box_y=[1638, 1787], note='the headword is printed large in the second band from the right; the form stands three bands further left, in the running text of its entry')
OCC = [dict(n=1, line0=23, column0=15, text='〈火' + RIGHT + '〉', spans_two_lines=False, new=chr(SLOT), band=4, minor='right', row=16, cell_box=[915, 2162, 1013, 2261], ink_box=[925, 2176, 1003, 2254],
            reading='《正字通》云：同 [the form]，俗省'),
       dict(n=2, line0=23, column0=30, text='〈\n火' + RIGHT + '〉', spans_two_lines=True, new='\n' + chr(SLOT), band=4, minor='left', row=2, cell_box=[817, 888, 915, 984], ink_box=[827, 899, 905, 973],
            reading='考說文古㷢不作 [the form]。《正字通》亦非')]
SPEC = dict(structure='lr', parts=['火', RIGHT])
EVENT_NAME = 'script.descriptive-chars'
# every character of the table written as code points as well, so that a look-alike literal cannot slip in
assert ord(RIGHT) == 0x22029 and ord(HEAD) == 0x24229 and ord(ZHA) == 0x3DE2 and SLOT == 0xE741 and T['name'] == 'e741'
assert [f'U+{ord(c):04X}' for c in T['ids']] == ['U+2FF0', 'U+706B', 'U+22029'] and [f'U+{ord(c):04X}' for c in ''.join(T['donors'])] == ['U+706B', 'U+22029']
assert [f'U+{ord(c):04X}' for c in T['token_one_line']] == ['U+3008', 'U+706B', 'U+22029', 'U+3009']
assert [f'U+{ord(c):04X}' for c in OCC[0]['text']] == ['U+3008', 'U+706B', 'U+22029', 'U+3009'] and [f'U+{ord(c):04X}' for c in OCC[1]['text']] == ['U+3008', 'U+000A', 'U+706B', 'U+22029', 'U+3009']
assert [o['band'] for o in OCC] == [4, 4] and HEADWORD_POSITION['band'] == 1 and [o['row'] for o in OCC] == [16, 2]
assert OCC[0]['new'] == chr(SLOT) and OCC[1]['new'] == '\n' + chr(SLOT) and T['headword_cp'] == 'U+24229'
assert [f'U+{ord(c):04X}' for c in T['site_para']] == ['U+300A', 'U+6B63', 'U+5B57', 'U+901A', 'U+300B', 'U+4E91', 'U+FF1A', 'U+540C', 'U+3008', 'U+706B', 'U+22029', 'U+3009', 'U+FF0C',
                                                        'U+4FD7', 'U+7701', 'U+3002', 'U+8003', 'U+8AAA', 'U+6587', 'U+53E4', 'U+3DE2', 'U+4E0D', 'U+4F5C', 'U+3008', 'U+706B', 'U+22029', 'U+3009', 'U+3002']


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(rec):
    return json.loads((EVID / rec).read_text(encoding='utf-8'))


def extension_reviewed(cnt):
    """the registry entry's sentence about the assistant's extension (freeze.py registers it with the entry; sweep_review.py keeps it
    equal to the record). "not listed by A or B" is read by font and code point, whatever the query (sweep_review.py)."""
    return (f"the assistant's extension after A and B: the top 50 of the rough composition and of the two print crops ({cnt['rows']['B50']} rows, "
            f"{cnt['rows_in_B50_not_listed_by_A_or_B']} of them not listed by A or B — by font and code point, whatever the query)")


def add_paths():
    for p in (str(REPO / 'tools/fonts'), str(REPO), str(BATCH / 'scripts')):
        if p not in sys.path:
            sys.path.insert(0, p)
