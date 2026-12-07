"""Shared table of this event: the three composition targets that have a same-form glyph already
(U+32746 ⿰山不 @1473, U+317AB ⿰忄柬 @1945, U+30007 ⿰丂丂 @2766 — page order).

    from copy_targets import COPIES, DONOR, REPO, EVID, FIG, PREV, SOURCES, FONTS, SIM, font_path
The same-form search (checkpoints A and B of spec v2 §3.1) was done on 2026-12-04/05 and is in the previous event's
evidence; it stopped the write (spec §3.1). The user decided on 2026-12-07: 「按建議把現成字形複製到標準碼位」 — copy the
existing glyph, unchanged, into the standard code point of guji-plane2.ttf (where the other C-class targets went).
The donor of U+317AB is the assistant's pick between the two same-form glyphs (the one already in the target font, and the
nearer of the two); the user was told both code points and approved "copy the existing glyph" without naming one.
"""
import sys
from pathlib import Path

REPO = Path('/Users/jwj/workspace/guji-ocr')
PREV = REPO / 'docs/research/evidence/2026-12-04-descriptive-chars-font'
PREV_FIG = REPO / 'docs/research/figures/2026-12-04-descriptive-chars-font'
sys.path.insert(0, str(PREV / 'scripts'))
from targets import TARGETS, REPO as _REPO, SOURCES, FONTS, SIM, SURVEY  # noqa: E402,F401

EVID = REPO / 'docs/research/evidence/2026-12-07-descriptive-chars-copy'
FIG = REPO / 'docs/research/figures/2026-12-07-descriptive-chars-copy'
SMALL = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')
TARGET_FONT = 'guji-plane2.ttf'
USER_DECISION = '「1. 按建議把現成字形複製到標準碼位。2. 正文更換字位，頁面上显示新字」（2026-12-07）'

DONOR = {   # code point of the target → the same-form glyph it is copied from (distances: sweep-review.json of 2026-12-04)
    'U+32746': dict(font='guji-planef.ttf', cp=0xF0017, distance=1.50, found='检查点 A：原刻裁片查询 planef 第 1 名'),
    'U+317AB': dict(font='guji-plane2.ttf', cp=0x2F8A4, distance=1.15, found='检查点 B：粗组合查询 plane2 第 1 名；planef U+F1D45（1.25）也是同形'),
    'U+30007': dict(font='guji-planef.ttf', cp=0xF708C, distance=0.72, found='检查点 B：粗组合查询 planef 第 1 名（原刻裁片查询的前 5 名里没有它）'),
}
COPIES = [t for t in TARGETS if t['code'] in DONOR]        # TARGETS is in page order
for t in COPIES:
    t['recipe'] = f"tools/fonts/sources/u{t['name']}-songti-v1.json"
assert [t['code'] for t in COPIES] == ['U+32746', 'U+317AB', 'U+30007'], [t['code'] for t in COPIES]
assert all(t['cat'] == 'C' for t in COPIES)


def font_path(name):
    return FONTS / name
