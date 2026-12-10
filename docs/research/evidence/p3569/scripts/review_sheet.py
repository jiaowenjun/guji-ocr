# -*- coding: utf-8 -*-
"""Labelled review sheets of the same-form search: every candidate of a font and query in one picture with its code point,
rank, distance and — when it has one — its IDS (figures/ue741/review-*.png). These are the pictures the readings recorded
by sweep_review.py were taken from. The three records shape-sweep-A.json, shape-sweep-B.json and shape-sweep-B50.json were
written by tools/fonts/guji_font_sweep.py before any layout work:

    A    planef, top 5 per query:      the user's crop, the two print crops (occ1, occ2), the parts 火 and \U00022029 as queries
    B    three small fonts, top 20:    the first rough composition
    B50  planef and plane2, top 50:    the first rough composition and the two print crops (the assistant's extension of B
                                       down the ranking, because the nearest of B were all 2.1 and farther while a same-form
                                       glyph measures 0.7–1.7)
The tool's own 380 px sheets of A and B are figures/ue741/sweep-*.png; of the extension they are not kept (the labelled
sheets show the same 300 rows; the tool gives them again from the same records).

    python3 review_sheet.py"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, FONTS, REPO  # noqa: E402

INDEX = REPO / 'apps/ids-font-tools/web/public/ids-unicode-index.json'
FALLBACK = REPO / 'apps/ids-font-tools/web/public/chise-fallback.json'
LABEL = ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 15)
PX, COLS = 190, 7
_faces = {}


def ids_of(inv, fb, cp):
    h = f'{cp:04X}' if cp <= 0xFFFF else f'{cp:05X}'
    ids = inv.get(h) or ([fb[h]] if fb.get(h) else [])
    return [i for i in ids if i] if ids and ids != [None] else []


WORDS = {'\u2ff0': 'lr', '\u2ff1': 'tb', '\u2ff2': 'lmr', '\u2ff3': 'tmb', '\u2ff4': 'surround', '\u2ff5': 'below3', '\u2ff6': 'below4',
         '\u2ff7': 'leftopen', '\u2ff8': 'topleft', '\u2ff9': 'topright', '\u2ffa': 'bottomleft', '\u2ffb': 'overlap'}


def parse(ids):
    """an IDS as a tree: an operator takes the two expressions that follow it"""
    c = ids[0]
    if c in WORDS:
        parts, rest = [], ids[1:]
        for _ in range(3 if c in '\u2ff2\u2ff3' else 2):          # ⿲ and ⿳ take three operands
            t, rest = parse(rest)
            parts.append(t)
        return (WORDS[c], *parts), rest
    return c, ids[1:]


def show(tree):
    """the IDS spelled out, because the operator glyphs are unreadable at label size: ⿰火里 becomes lr(火 里)"""
    if isinstance(tree, str):
        return tree
    return tree[0] + '(' + ' '.join(show(t) for t in tree[1:]) + ')'


def label_ids(ids):
    out = []
    for i in ids:
        try:
            tree, rest = parse(i)
            assert rest == '', i
            out.append(show(tree))
        except (AssertionError, IndexError):
            # an IDS of the index that is not a well-formed tree (a character before the operator, three operands after ⿰ …): spelled flat
            out.append(''.join(WORDS.get(c, c) + (' ' if c in WORDS else '') for c in i))
    return ' / '.join(out)


def render(font, cp, px):
    face = _faces.get((font, px))
    if face is None:
        face = ImageFont.truetype(str(FONTS / font), px)
        _faces[(font, px)] = face
    im = Image.new('L', (px + 40, px + 40), 255)
    ImageDraw.Draw(im).text((20 + px / 2, 20 + px / 2 + px * 0.04), chr(cp), font=face, fill=0, anchor='mm')
    return im if im.getbbox() else None


def sheet(result, font, query, title, rows, first, out, inv, fb):
    n = len(rows)
    lines = (n + COLS - 1) // COLS
    im = Image.new('RGB', (COLS * (PX + 40) + 10, lines * (PX + 86) + 50), 'white')
    d = ImageDraw.Draw(im)
    d.text((10, 8), title, font=LABEL, fill='black')
    for i, r in enumerate(rows):
        cp = int(r['cp'][2:], 16)
        g = render(font, cp, PX)
        x, y = 10 + (i % COLS) * (PX + 40), 44 + (i // COLS) * (PX + 86)
        if g is not None:
            im.paste(g, (x, y))
        ids = ids_of(inv, fb, cp)
        txt = label_ids(ids)[:60] if ids else '(no IDS)'
        d.text((x + 4, y + PX + 40), f"#{first + i} {r['cp']} {r['score']:.2f}", font=LABEL, fill=(180, 0, 0))
        d.text((x + 4, y + PX + 62), txt, font=LABEL, fill='black')
    im.save(out)
    print(Path(out).name, im.size, f'ranks {first}–{first + n - 1}')
    return out


def main():
    inv = {}
    fb = json.loads(FALLBACK.read_text(encoding='utf-8'))
    for ids, v in json.loads(INDEX.read_text(encoding='utf-8'))['index'].items():
        for e in v:
            inv.setdefault(e[0], []).append(ids)
    FIG.mkdir(parents=True, exist_ok=True)
    plan = []                                       # what was written, for sweep-review.json to assert against
    for tag, n_keep in (('A', 5), ('B', 20), ('B50', 50)):
        res = json.loads((EVID / f'shape-sweep-{tag}.json').read_text(encoding='utf-8'))
        for f in res['fonts']:
            short = f['font'][5:-4]
            for qname, rows in f['top'].items():
                assert len(rows) == n_keep, (tag, f['font'], qname, len(rows))
                name = f'review-{tag}-{short}-{qname}'
                head = f"{f['font']} — query {qname} — ranks {{a}}–{{b}} of {n_keep} (rank, code point, distance, IDS)"
                if tag == 'B50':
                    # ranks 1–20 of the rough query are checkpoint B's lists and are on the B sheets; the lists of 50 are cut in 1–20 and 21–50
                    parts = [(21, 50, '-21-50')] if qname == 'rough' else [(1, 20, '-1-20'), (21, 50, '-21-50')]
                    for a, b, suffix in parts:
                        plan.append(sheet(res, f['font'], qname, head.format(a=a, b=b), rows[a - 1:b], a, FIG / f'{name}{suffix}.png', inv, fb))
                else:
                    plan.append(sheet(res, f['font'], qname, head.format(a=1, b=n_keep), rows, 1, FIG / f'{name}.png', inv, fb))
    print(len(plan), 'sheets')


if __name__ == '__main__':
    main()
