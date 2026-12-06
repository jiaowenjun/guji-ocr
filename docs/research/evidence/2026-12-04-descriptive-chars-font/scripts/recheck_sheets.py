"""Recheck sheets at reading size, made after the user (2026-12-05) took U+E729 and U+E737 out of the same-form list:
the two had been called same-form off 325 px sheets, where the part differences were not seen.

    python3 recheck_sheets.py
1. every checkpoint-B candidate of the two targets (three fonts × top 20) at about 300 px beside the print crop and the
   rough composition, 12 tiles per page: figures/<event>/recheck-<name>-<n>.png
2. each remaining same-form find and each removed one beside the print crop, the rough composition and a reference glyph
   of the same family, each glyph 500 px, at most three tiles a sheet so that nothing is shrunk when viewed:
   figures/<event>/big-<name>-<n>.png (the items are in BIG below)
Readings are the assistant's; the user decides.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, EVID, FIG, SIM, REPO

F = REPO / 'apps/guji-preview-grid/public/fonts'
S = REPO / 'tools/fonts/sources'
T = {t['name']: t for t in TARGETS}
LABEL = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 15)
from fontTools.ttLib import TTFont
LABEL_FONTS = [(TTFont(str(F / n), lazy=True).getBestCmap(), ImageFont.truetype(str(F / n), 17))
               for n in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')]
# font file, code point, short label
BIG = {
    'e729': [[('guji-planef.ttf', 0xF8BD7, 'removed: planef U+F8BD7')],
             [('guji-planef.ttf', 0xF8BD7, 'planef U+F8BD7'), ('guji-planef.ttf', 0xF6EF0, 'planef U+F6EF0: nearest to 宷'), ('guji-plane0.ttf', 0x5BB7, '宷 plane0')]],
    'e737': [[('guji-planef.ttf', 0xF0DFE, 'removed: planef U+F0DFE')],
             [('guji-planef.ttf', 0xF0DFE, 'planef U+F0DFE'), ('guji-plane2.ttf', 0x200A4, '𠂤 plane2'), ('guji-plane0.ttf', 0x4F86, '來 plane0')],
             [('guji-planef.ttf', 0xF66CC, 'planef #2 U+F66CC'), ('guji-plane2.ttf', 0x26818, 'plane2 #2 U+26818'), ('guji-plane2.ttf', 0x28756, 'plane2 #1 U+28756')],
             [('guji-planef.ttf', 0xF1F1C, 'planef U+F1F1C: nearest to 𠂤'), ('guji-planef.ttf', 0xF67E5, 'planef U+F67E5'), ('guji-plane2.ttf', 0x200A4, '𠂤 plane2')]],
    '30007': [[('guji-planef.ttf', 0xF708C, 'same form: planef U+F708C')]],
    '32746': [[('guji-planef.ttf', 0xF0017, 'same form: planef U+F0017')]],
    '317ab': [[('guji-plane2.ttf', 0x2F8A4, 'same form: plane2 U+2F8A4')],
              [('guji-planef.ttf', 0xF1D45, 'same form: planef U+F1D45'), ('guji-plane2.ttf', 0x2F8A4, 'same form: plane2 U+2F8A4'), ('guji-plane0.ttf', 0x67EC, '柬 plane0')]],
}


def draw_label(draw, xy, text, fill=0):
    """ASCII in Arial, everything else from the first project font that maps the character"""
    x, y = xy
    for ch in text:
        font = next((f for cmap, f in LABEL_FONTS if ord(ch) in cmap), LABEL) if ord(ch) >= 0x80 else LABEL
        draw.text((x, y), ch, font=font, fill=fill)
        x += draw.textlength(ch, font=font)


def glyph(path, cp, px):
    image = Image.new('L', (px * 2, px * 2), 255)
    ImageDraw.Draw(image).text((px // 2, px // 3), chr(cp), font=ImageFont.truetype(str(path), px), fill=0)
    return image


def trim(image, m=6):
    ink = np.asarray(image) < 128
    ys, xs = np.where(ink)
    return image.crop((max(xs.min() - m, 0), max(ys.min() - m, 0), xs.max() + m + 1, ys.max() + m + 1))


def fit(image, h):
    w = max(int(round(image.width * h / image.height)), 1)
    return image.resize((w, h), Image.LANCZOS)


def all_pages(name, sweep, px=420):
    tiles = [(Image.open(S / f'{name}-scan-original.png'), f'print @{T[name]["page"]}'), (Image.open(SIM / 'packages' / T[name]['key'] / 'rough.png'), 'rough')]
    for f in sweep['fonts']:
        for i, c in enumerate(f['top'][name]):
            tiles.append((glyph(REPO / f['path'], int(c['cp'][2:], 16), px), f"{f['font'][5:-4]}#{i + 1} {c['cp']} {c['score']:.2f}"))
    cols, cell, pad, per_page = 4, px + 10, 12, 12
    pages = []
    for p0 in range(0, len(tiles), per_page):
        part = tiles[p0:p0 + per_page]
        rows = (len(part) + cols - 1) // cols
        sheet = Image.new('L', (cols * (cell + pad) + pad, rows * (cell + 26) + pad), 255)
        draw = ImageDraw.Draw(sheet)
        for k, (image, label) in enumerate(part):
            x, y = pad + (k % cols) * (cell + pad), pad + (k // cols) * (cell + 26)
            g = fit(trim(image), cell)
            sheet.paste(g, (x + (cell - g.width) // 2, y + 22))
            draw_label(draw, (x, y + 2), label)
        out = FIG / f'recheck-{name}-{p0 // per_page}.png'
        sheet.save(out)
        pages.append(out)
    return pages, len(tiles) - 2


def big(name, groups):
    """the first sheet: print crop, rough composition and the first item; further sheets: reference glyphs only"""
    made, h, pad = [], 500, 16
    for n, items in enumerate(groups, 1):
        tiles = []
        if n == 1:
            tiles = [(Image.open(S / f'{name}-scan-original.png'), f'print @{T[name]["page"]}'), (Image.open(SIM / 'packages' / T[name]['key'] / 'rough.png'), 'rough')]
        tiles += [(glyph(F / font, cp, 760), label) for font, cp, label in items]
        assert len(tiles) <= 3, (name, n, len(tiles))
        ims = [(fit(trim(image), h), label) for image, label in tiles]
        width = sum(i.width for i, _ in ims) + pad * (len(ims) + 1)
        assert width <= 1730, (name, n, width)  # above about 1750 px a sheet gets shrunk when viewed
        sheet = Image.new('L', (width, h + 2 * pad + 20), 255)
        draw = ImageDraw.Draw(sheet)
        x = pad
        for image, label in ims:
            sheet.paste(image, (x, pad + 20))
            draw_label(draw, (x, pad), label)
            x += image.width + pad
        out = FIG / f'big-{name}-{n}.png'
        sheet.save(out)
        made.append(out)
    return made


def main():
    sweep = json.loads((EVID / 'shape-sweep-B.json').read_text())
    made = []
    for name in ('e729', 'e737'):
        pages, count = all_pages(name, sweep)
        print(name, count, 'candidates on', len(pages), 'pages')
        made += pages
    for name, groups in BIG.items():
        made += big(name, groups)
    for m in made:
        print(m.relative_to(REPO), Image.open(m).size)


if __name__ == '__main__':
    main()
