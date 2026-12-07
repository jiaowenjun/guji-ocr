# -*- coding: utf-8 -*-
"""Review sheets of the same-form search: every candidate of a font and query side by side with its IDS (when it has one),
large enough to read the parts (the tool's own 380 px sheets are kept as well, figures/p3065/sweep-*.png). Each candidate's
IDS is looked up in the ids-font-tools index and its CHISE fallback; candidates without an IDS have to be read off the
sheet by the assistant (the readings are in sweep_review.py).

    var/venvs/scan-grid/bin/python review_sheet.py
Reads <event>/shape-sweep-A.json and shape-sweep-B.json; writes figures/p3065/review-<A|B>-<font>-<query>.png."""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, FONTS, REPO  # noqa: E402

INDEX = REPO / 'apps/ids-font-tools/web/public/ids-unicode-index.json'
FALLBACK = REPO / 'apps/ids-font-tools/web/public/chise-fallback.json'
LABEL = ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 15)
_faces = {}
inv, fb = None, None


def ids_of(cp):
    h = f'{cp:04X}' if cp <= 0xFFFF else f'{cp:05X}'
    ids = inv.get(h) or ([fb[h]] if fb.get(h) else [])
    return [i for i in ids if i] if ids and ids != [None] else []


def render(font, cp, px):
    """the glyph as the font draws it (FreeType), centred in a px+40 box; None when it draws nothing"""
    face = _faces.get(font)
    if face is None:
        face = ImageFont.truetype(str(FONTS / font), px)
        _faces[font] = face
    im = Image.new('L', (px + 40, px + 40), 255)
    ImageDraw.Draw(im).text((20 + px / 2, 20 + px / 2 + px * 0.04), chr(cp), font=face, fill=0, anchor='mm')
    return im if im.getbbox() else None


def sheet(result, font, query, tag, out, px=190, cols=7):
    rec = next(f for f in result['fonts'] if f['font'] == font)
    rows = rec['top'][query]
    n = len(rows)
    r_ = (n + cols - 1) // cols
    im = Image.new('RGB', (cols * (px + 40) + 10, r_ * (px + 86) + 50), 'white')
    d = ImageDraw.Draw(im)
    d.text((10, 8), f"{font} — query {query} — top {n} (rank, code point, distance, IDS)", font=LABEL, fill='black')
    for i, r in enumerate(rows):
        cp = int(r['cp'][2:], 16)
        g = render(font, cp, px)
        x, y = 10 + (i % cols) * (px + 40), 44 + (i // cols) * (px + 86)
        if g is not None:
            im.paste(g, (x, y))
        ids = ids_of(cp)
        txt = ' / '.join(ids)[:26] if ids else '(no IDS)'
        d.text((x + 4, y + px + 40), f"#{i + 1} {r['cp']} {r['score']:.2f}", font=LABEL, fill=(180, 0, 0))
        d.text((x + 4, y + px + 62), txt, font=LABEL, fill='black')
    im.save(out)
    print(out.name, im.size, n, 'candidates')


def main():
    global inv, fb
    inv, fb = {}, json.loads(FALLBACK.read_text(encoding='utf-8'))
    for ids, v in json.loads(INDEX.read_text(encoding='utf-8'))['index'].items():
        for e in v:
            inv.setdefault(e[0], []).append(ids)
    FIG.mkdir(parents=True, exist_ok=True)
    for tag in ('A', 'B'):
        res = json.loads((EVID / f'shape-sweep-{tag}.json').read_text(encoding='utf-8'))
        for f in res['fonts']:
            for q in f['top']:
                sheet(res, f['font'], q, tag, FIG / f"review-{tag}-{f['font'][5:-4]}-{q}.png")


if __name__ == '__main__':
    main()
