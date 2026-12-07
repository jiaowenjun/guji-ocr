# -*- coding: utf-8 -*-
"""Shared table of this event: one target.

    from common import T, SPEC, REPO, EVID, FIG, SOURCES, FONTS, BATCH, PREV, sha_file, load
The target is the form the station wrote as 〈氏攵〉 in the \U00023D8C entry of page 3010: ⿰氏攵, not encoded (the CHISE snapshot
has no character of that IDS), so a project PUA slot. The slot is the next free one after the 26 of 2026-12-05 (U+E739 was
the last; the assistant took U+E740 — the user's rule for that batch was page order). The glyph is built with the scripts of
the 2026-12-04 batch (imported, not copied): component forms from the font's own compound characters, then the same
condensing and fitting."""
import hashlib
import json
import sys
from pathlib import Path

REPO = Path('/Users/jwj/workspace/guji-ocr')
EVID = REPO / 'docs/research/evidence/ue740'
FIG = REPO / 'docs/research/figures/ue740'
SOURCES = REPO / 'tools/fonts/sources'
FONTS = REPO / 'apps/guji-preview-grid/public/fonts'
BATCH = REPO / 'docs/research/evidence/2026-12-04-descriptive-chars-font'
COPY = REPO / 'docs/research/evidence/2026-12-07-descriptive-chars-copy'
PREV = BATCH                                              # the scripts whose functions are imported (forms.py, build_glyphs.py …)
SMALL = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')
ALL_FONTS = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')
TARGET_FONT = 'guji-plane0.ttf'
REGISTRY = REPO / 'apps/guji-preview-grid/src/pua-registry.json'
PAGE_IMAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages_original/06.巳集/06_0068_L.jpg')
SITE_IMAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/3010.jpg')

T = dict(key='p3010-0', page=3010, occurrence=0, cat='D', ids='⿰氏攵', code='U+E740', cp=0xE740, name='e740', token='〈氏\n攵〉',
         token_one_line='〈氏攵〉', donors=['氏', '攵'], headword='\U00023D8C', headword_cp='U+23D8C', headword_ids='⿰氵⿰氏攵',
         site_para='【集韻】汶或从〈氏攵〉。詳汶字註。', gj='datasets/kangxi-gold/annotations/3010.gj',
         history='datasets/kangxi-gold/edit-history/3010.jsonl', recipe='tools/fonts/sources/e740-songti-v1.json',
         scan_original='tools/fonts/sources/e740-scan-original.png', scan_mask='tools/fonts/sources/e740-scan-mask.png')
SPEC = dict(structure='lr', parts=['氏', '攵'])
EVENT_NAME = 'script.descriptive-chars'
# every character of the table written as code points as well, so that a look-alike literal cannot slip in
assert [f'U+{ord(c):04X}' for c in T['ids']] == ['U+2FF0', 'U+6C0F', 'U+6535'] and [f'U+{ord(c):04X}' for c in ''.join(T['donors'])] == ['U+6C0F', 'U+6535']
assert [f'U+{ord(c):04X}' for c in T['token']] == ['U+3008', 'U+6C0F', 'U+000A', 'U+6535', 'U+3009'] and f'U+{ord(T["headword"]):04X}' == 'U+23D8C'
assert [f'U+{ord(c):04X}' for c in T['headword_ids']] == ['U+2FF0', 'U+6C35', 'U+2FF0', 'U+6C0F', 'U+6535'] and [f'U+{ord(c):04X}' for c in T['site_para'][:6]] == ['U+3010', 'U+96C6', 'U+97FB', 'U+3011', 'U+6C76', 'U+6216']


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(rec):
    return json.loads((EVID / rec).read_text(encoding='utf-8'))


def add_paths():
    for p in (str(REPO / 'tools/fonts'), str(REPO / 'tools'), str(BATCH / 'scripts')):
        if p not in sys.path:
            sys.path.insert(0, p)
