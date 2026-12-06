"""Review sheets for the built glyphs: every target in a row — the print crop, the glyph at 220 / 72 / 40 / 24 px, its
parts alone at 150 px, and for every part the glyph its form was taken from (at 150 px, to compare stroke weight and
proportion with real glyphs of the font).
    python3 review.py [target …]        → figures/<event>/glyph-review-<n>.png
The sheets were read by the assistant (2026-12-05)."""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.pens.recordingPen import RecordingPen
from fontTools.svgLib.path import parse_path
from fontTools.ttLib import TTFont
from xml.sax.saxutils import unescape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, EVID, FIG, SOURCES, FONTS  # noqa: E402
import build_glyphs as G  # noqa: E402

SMALL = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 12)
BIG = 150
LABEL_FONTS = [(TTFont(str(FONTS / n), lazy=True).getBestCmap(), ImageFont.truetype(str(FONTS / n), 14)) for n in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')]


def draw_label(draw, xy, text, fill=0):
    """ASCII in Arial, everything else from the first project font that maps the character"""
    x, y = xy
    for ch in text:
        font = next((f for cmap, f in LABEL_FONTS if ord(ch) in cmap), SMALL) if ord(ch) >= 0x80 else SMALL
        draw.text((x, y), ch, font=font, fill=fill)
        x += draw.textlength(ch, font=font)


def glyph_from_path(path):
    """a contour list from an SVG path (the quadratic curves the recipes carry)"""
    rec = RecordingPen()
    parse_path(unescape(path), rec)
    pens, cur = [], RecordingPen()
    for op, args in rec.value:
        getattr(cur, op)(*args)
        if op == 'closePath':
            pens.append(cur)
            cur = RecordingPen()
    if cur.value:
        pens.append(cur)
    return pens


def real_image(fontname, ch, px):
    im = Image.new('L', (int(px * 1.6), int(px * 1.6)), 255)
    ImageDraw.Draw(im).text((px * 0.3, px * 0.3 + px * 0.86), ch, font=ImageFont.truetype(str(FONTS / fontname), px), fill=0, anchor='ls')
    a = np.asarray(im)
    ys, xs = np.where(a < 250)
    return im.crop((xs.min() - 1, ys.min() - 1, xs.max() + 2, ys.max() + 2))


def row(t, pkg):
    src = Image.open(SOURCES / f"{t['name']}-scan-original.png").convert('L')
    tiles = [('print', src.resize((220, int(220 * src.height / src.width)), Image.LANCZOS))]
    for px, n in ((220, 1), (72, 1), (40, 2), (24, 3)):
        im = Image.open(pkg / f'glyph-{px}.png')
        strip = Image.new('L', (im.width * n + 6 * (n - 1), im.height), 255)
        for i in range(n):
            strip.paste(im, (i * (im.width + 6), 0))
        tiles.append((f'{px}px', strip))
    rec = json.loads((pkg / 'recipe.json').read_text())
    for c in rec['components']:
        tiles.append((c['role'], G.image_of(glyph_from_path(c['path']), BIG)))
        tiles.append(('from' if c['kind'] == 'form' else c['source_char'], real_image(c['source_font'], c['source_char'], BIG)))
    return tiles, rec


def main():
    want = set(sys.argv[1:])
    rows = []
    for t in TARGETS:
        pkg = EVID / 'packages' / t['key']
        if not (pkg / 'recipe.json').exists() or (want and t['name'] not in want):
            continue
        tiles, rec = row(t, pkg)
        rows.append((t, tiles, rec))
    per, LAB, H = 4, 200, 250
    FIG.mkdir(parents=True, exist_ok=True)
    for p0 in range(0, len(rows), per):
        page = rows[p0:p0 + per]
        im = Image.new('L', (1730, len(page) * (H + 24) + 6), 255)
        d = ImageDraw.Draw(im)
        for k, (t, tiles, rec) in enumerate(page):
            y0 = 6 + k * (H + 24)
            draw_label(d, (6, y0 + 2), f"{t['code']} {t['ids']}")
            d.text((6, y0 + 22), f"@{t['page']}  cat {t['cat']}", font=SMALL, fill=0)
            d.text((6, y0 + 38), t['key'], font=SMALL, fill=0)
            x, y = LAB, y0 + 22
            for lab, tile in tiles:
                if tile.height > H:
                    tile = tile.resize((max(int(round(tile.width * H / tile.height)), 1), H), Image.LANCZOS)
                d.text((x, y0), lab, font=SMALL, fill=0)
                im.paste(tile, (x, y))
                x += tile.width + 10
            draw_label(d, (LAB, y0 + H + 4), '  |  '.join(c['summary'] for c in rec['components']))
        out = FIG / f'glyph-review-{p0 // per}.png'
        im.save(out)
        print(out, im.size)


if __name__ == '__main__':
    main()
