# -*- coding: utf-8 -*-
"""Shared table of this event: one target, page 3065.

    from common import T, SPEC, REPO, EVID, FIG, FONTS, BATCH, sha_file, load
The target is the form the station wrote as 〈氵\\U000262B4〉 in the \\U00023E75 entry of page 3065: ⿰氵\\U000262B4, not encoded (the CHISE snapshot
has no character of that IDS and no IDS contains \\U000262B4 at all; the encoded water-radical characters were screened by shape).
The same-form search before any layout work (sweep_review.py) found the form already in the vendor's plane-15 font:
planef U+F7D39. So nothing was written to a font, the registry or the drafts (spec §3.1): the code point, the enlarged
comparison and the distance go to the user, who decides between the vendor's code (as @617 and @668) and a project slot
(U+E741 would have been the assistant's pick: the next free slot after U+E740 of 2026-12-07; page order 3010, then 3065).
The event is named after the page, not after a slot, because no slot was opened.

Coverage note: during the survey the assistant twice stated that no project font had \\U000262B4 or the headword \\U00023E75; that was
wrong (the plane2 font maps both, the large font the headword) — coverage is read from the fonts' own cmap tables in audit_pre.py."""
import hashlib
import json
import sys
from pathlib import Path

REPO = Path('/Users/jwj/workspace/guji-ocr')
EVID = REPO / 'docs/research/evidence/p3065'
FIG = REPO / 'docs/research/figures/p3065'
OUT = EVID / 'unihan-screen'                                    # the encoded-form screening's records
SOURCES = REPO / 'tools/fonts/sources'                          # where a replenishment would put its crops; this event put nothing there
FONTS = REPO / 'apps/guji-preview-grid/public/fonts'
BATCH = REPO / 'docs/research/evidence/2026-12-04-descriptive-chars-font'
PREV = BATCH
SMALL = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')
ALL_FONTS = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')
TARGET_FONT = 'guji-plane0.ttf'
REGISTRY = REPO / 'apps/guji-preview-grid/src/pua-registry.json'
PAGE_IMAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages_original/06.巳集/06_0096_R.jpg')
SITE_IMAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/3065.jpg')
HANA = {'A': Path.home() / 'Library/Fonts/HanaMinA.ttf', 'B': Path.home() / 'Library/Fonts/HanaMinB.ttf'}   # reading aid only: has the SIP

T = dict(key='p3065-0', page=3065, occurrence=0, cat='D', ids='⿰氵' + '\U000262B4', name='p3065',
         # the same-form glyph of the vendor plane and the project slot that would have been opened instead
         vendor='U+F7D39', vendor_cp=0xF7D39, vendor_font='guji-planef.ttf', slot='U+E741', slot_cp=0xE741,
         token='〈氵' + '\U000262B4' + '〉', token_one_line='〈氵' + '\U000262B4' + '〉', donors=['氵', '\U000262B4'],
         headword='\U00023E75', headword_cp='U+23E75', headword_ids='⿰氵⿱山' + '\U00008034', headword_mark='增',
         site_para='【廣韻】女法切【集韻】暱法切，\U00020024音\U0000438E。〈氵\U000262B4〉\U00023E75，水貌。',
         gj='datasets/kangxi-gold/annotations/3065.gj', history='datasets/kangxi-gold/edit-history/3065.jsonl',
         scan_original='docs/research/evidence/p3065/queries/scan-original.png', scan_mask='docs/research/evidence/p3065/queries/scan-mask.png')
SPEC = dict(structure='lr', parts=['氵', '\U000262B4'])
EVENT_NAME = 'script.descriptive-chars'
# every character of the table written as code points as well, so that a look-alike literal cannot slip in
# (the lists were taken from the sources' own bytes — CHISE for the IDS, the crawl database for the station text — never typed by hand:
#  a hand-typed list once "corrected" a right literal 耳 U+8034 into 耴 U+8074; the sources are compared again in audit_pre.py)
assert [f'U+{ord(c):04X}' for c in T['ids']] == ['U+2FF0', 'U+6C35', 'U+262B4'] and [f'U+{ord(c):04X}' for c in ''.join(T['donors'])] == ['U+6C35', 'U+262B4']
assert [f'U+{ord(c):04X}' for c in T['token']] == ['U+3008', 'U+6C35', 'U+262B4', 'U+3009'] and T['token'] == T['token_one_line'] and '\n' not in T['token']
assert f'U+{ord(T["headword"]):04X}' == 'U+23E75' and T['headword_mark'] == '\U0000589E'
assert [f'U+{ord(c):04X}' for c in T['headword_ids']] == ['U+2FF0', 'U+6C35', 'U+2FF1', 'U+5C71', 'U+8034']
assert [f'U+{ord(c):04X}' for c in T['site_para']] == ['U+3010', 'U+5EE3', 'U+97FB', 'U+3011', 'U+5973', 'U+6CD5', 'U+5207', 'U+3010', 'U+96C6', 'U+97FB',
                                                        'U+3011', 'U+66B1', 'U+6CD5', 'U+5207', 'U+FF0C', 'U+20024', 'U+97F3', 'U+438E', 'U+3002', 'U+3008',
                                                        'U+6C35', 'U+262B4', 'U+3009', 'U+23E75', 'U+FF0C', 'U+6C34', 'U+8C8C', 'U+3002']
assert T['vendor'] == f"U+{T['vendor_cp']:05X}" and T['slot'] == f"U+{T['slot_cp']:04X}"


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(rec):
    return json.loads((EVID / rec).read_text(encoding='utf-8'))


def add_paths():
    for p in (str(REPO / 'tools/fonts'), str(REPO / 'tools'), str(BATCH / 'scripts')):
        if p not in sys.path:
            sys.path.insert(0, p)
