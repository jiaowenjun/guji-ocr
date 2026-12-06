"""Shared table of this event's targets: the 34 composition targets of the simulation
(26 unencoded forms → project PUA U+E720–E739 in page order; 8 standard codepoints → guji-plane2).

    from targets import TARGETS, by_code, REPO, EVID, FIG, SIM, SURVEY, name_of
Each target: dict(key, page, occurrence, cat, ids, code ('U+E720'), name ('e720' | 'u2ec1f'), token, donors [leaf chars]).
The PUA slots are the user's decision of 2026-12-04 (「D 類 26 字的私有區字位按 U+E720–E739 的頁序分配」);
the four arrangement variants (@1327／@1708／@1877／@2749) are new slots as well (「四個排列異構字不逕用」).
"""
import json
from pathlib import Path

REPO = Path('/Users/jwj/workspace/guji-ocr')
EVID = REPO / 'docs/research/evidence/2026-12-04-descriptive-chars-font'
FIG = REPO / 'docs/research/figures/2026-12-04-descriptive-chars-font'
SIM = REPO / 'docs/research/evidence/2026-12-04-descriptive-chars-sim'
SURVEY = REPO / 'docs/research/evidence/2026-12-03-descriptive-chars'
SOURCES = REPO / 'tools/fonts/sources'
FONTS = REPO / 'apps/guji-preview-grid/public/fonts'
SCRATCH = Path('/tmp/font-event-20261204')
IDS_OPERATORS = set(chr(c) for c in range(0x2FF0, 0x3000))


def leaves(ids):
    """The characters the description names (everything that is not an IDS operator)."""
    return list(dict.fromkeys(c for c in ids if c not in IDS_OPERATORS))


def name_of(code):
    return code[2:].lower()


_comp = [t for t in json.loads((SIM / 'compose.json').read_text()) if 'error' not in t]
_tokens = {(r['page'], r['occurrence']): r for r in json.loads((SURVEY / 'tokens.json').read_text())}
TARGETS = [dict(key=t['key'], page=t['page'], occurrence=t['occurrence'], cat=t['cat'], ids=t['ids'], code=t['code'],
                name=name_of(t['code']), token=t['token'], donors=leaves(t['ids']),
                note=_tokens[(t['page'], t['occurrence'])]['note'],
                position=_tokens[(t['page'], t['occurrence'])]['position'],
                pixel_box=_tokens[(t['page'], t['occurrence'])]['pixel_box'],
                image=_tokens[(t['page'], t['occurrence'])]['image'],
                headword=_tokens[(t['page'], t['occurrence'])]['headword'],
                head_page=_tokens[(t['page'], t['occurrence'])]['head_page'],
                site_para=_tokens[(t['page'], t['occurrence'])]['site_para'],
                parts=t['parts'], contours=t.get('contours'), points=t.get('points'), bounds=t.get('bounds'),
                request=t['request'], custom=t.get('custom', False))
           for t in _comp]
BY_KEY = {t['key']: t for t in TARGETS}
BY_CODE = {t['code']: t for t in TARGETS}
PUA = [t for t in TARGETS if t['cat'] == 'D']
STD = [t for t in TARGETS if t['cat'] == 'C']
# the same unencoded character occurs twice in the drafts (@983): one slot, the simulation kept one target
DUP = {983: [r for r in json.loads((SURVEY / 'tokens.json').read_text()) if r['page'] == 983]}
