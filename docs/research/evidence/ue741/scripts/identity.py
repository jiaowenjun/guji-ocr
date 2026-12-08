# -*- coding: utf-8 -*-
"""The identity of the printed form, as pictures: the two printed cells beside the right part as the project fonts and
HanaMinB draw it, beside the near kin and the neighbouring characters of the entry (figures/ue741/identity-*.png), the right
part of each cell alone at ×10 (right-occ1-x10.png, right-occ2-x10.png, right-both-x10.png) and the two cells in their
columns (zone-occ1.png, zone-occ2.png: cell box red, kept ink blue).

What the pictures show (read by the assistant, 2026-12-08): the right part of the print is \U00022029 — on top the hooked
stroke with a central upright and two ticks on either side (U+200B9), below a horizontal with a left-falling stroke over
工 (⿸丆工); every stroke of it is in the plane2, the large and the HanaMinB glyph, and the two printings agree. The nearest
encoded form \U000243EF has an enclosure with 亂-like strokes inside over 土 on the right: another character. The station
writes the same form as 〈火\\U00022029〉 twice and has \U00022029 itself as an entry (「差古作…」).

    var/venvs/scan-grid/bin/python identity.py"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ALL_FONTS, EVID, FIG, FONTS, OCC, PAGE_IMAGE, REPO, RIGHT, SPEC, ZHA, HEAD  # noqa: E402,F401

HANA_B = Path.home() / 'Library/Fonts/HanaMinB.ttf'
LABEL = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 15)
TOP = '\U000200B9'        # the top component of the right part
KIN = '\U000243EF'        # ⿰火⿱㢴土: fire on the left, an enclosure with strokes inside over 土 on the right
XIE = '\u5DEE'           # U+5DEE, the character the station's entry of the right part names (「差古作…」)
RIGHT_WINDOW = {1: (955, 2162, 1013, 2256), 2: (857, 888, 915, 978)}       # page pixels: the right 58 px of each cell box
ZONE = {1: (817, 2020, 1199, 2560), 2: (760, 697, 1020, 1330)}             # page pixels around each cell
assert [f'U+{ord(c):04X}' for c in (TOP, KIN, XIE, RIGHT, ZHA, HEAD)] == ['U+200B9', 'U+243EF', 'U+5DEE', 'U+22029', 'U+3DE2', 'U+24229']


def glyph(font, cp, px):
    """the character drawn from the font at px px, or None when the font does not map it"""
    from fontTools.ttLib import TTFont
    with TTFont(str(font), lazy=True) as f:
        if cp not in f.getBestCmap():
            return None
    face = ImageFont.truetype(str(font), px)
    im = Image.new('L', (px + 40, px + 40), 255)
    ImageDraw.Draw(im).text((px / 2 + 20, px / 2 + 20 + px * 0.04), chr(cp), font=face, fill=0, anchor='mm')
    return im if im.getbbox() else None


def crop(n, k):
    pic = Image.open(EVID / 'queries' / f'occ{n}-scan-original.png').convert('L')
    return pic.resize((pic.width * k, pic.height * k), Image.LANCZOS)


def row(cells, out, cell_w=None):
    """cells: (picture or None, label); pictures are pasted on a light ground, labelled underneath"""
    w = cell_w or max((p.width if p else 0) for p, _ in cells) + 20
    h = max((p.height if p else 0) for p, _ in cells)
    im = Image.new('L', (w * len(cells) + 10, h + 60), 235)
    d = ImageDraw.Draw(im)
    for i, (p, label) in enumerate(cells):
        x = 10 + i * w
        if p is not None:
            im.paste(p, (x + (w - 20 - p.width) // 2, 10))
        d.text((x, h + 24), label, font=LABEL, fill=0)
    im.save(FIG / out)
    print(out, im.size)


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    P0, P2, PL = (FONTS / n for n in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-large.ttf'))
    fonts = {n: FONTS / n for n in ALL_FONTS}
    small = 300
    cells = [(crop(1, 4), 'print, occurrence 1'), (crop(2, 4), 'print, occurrence 2')]
    for label, font, cp in (('large', PL, RIGHT), ('plane2', P2, RIGHT), ('plane2', P2, KIN), ('large', PL, ZHA), ('plane0', P0, ZHA),
                            ('large', PL, HEAD), ('large', PL, XIE), ('large', PL, TOP)):
        cp = ord(cp)
        cells.append((glyph(font, cp, small), f'{label} U+{cp:04X}' if cp <= 0xFFFF else f'{label} U+{cp:05X}'))
    row(cells, 'identity-sheet.png')
    px = 440
    row([(crop(1, 6), 'print, occurrence 1 ×6'), (crop(2, 6), 'print, occurrence 2 ×6'),
         (glyph(P2, ord(RIGHT), px), 'plane2 ' + f'U+{ord(RIGHT):05X}'), (glyph(PL, ord(RIGHT), px), 'large ' + f'U+{ord(RIGHT):05X}')], 'identity-zoom-1.png')
    row([(glyph(P2, ord(KIN), px), 'plane2 ' + f'U+{ord(KIN):05X} (near kin)'),
         (glyph(HANA_B, ord(RIGHT), px), 'HanaMinB ' + f'U+{ord(RIGHT):05X}'), (glyph(HANA_B, ord(KIN), px), 'HanaMinB ' + f'U+{ord(KIN):05X}')], 'identity-zoom-2.png')
    # the right part of each cell alone, ×10 from the scan
    image = Image.open(PAGE_IMAGE).convert('L')
    rights = {}
    for n, box in RIGHT_WINDOW.items():
        pic = image.crop(box)
        rights[n] = pic.resize((pic.width * 10, pic.height * 10), Image.LANCZOS)
        rights[n].save(FIG / f'right-occ{n}-x10.png')
        print(f'right-occ{n}-x10.png', rights[n].size)
    row([(rights[1], 'occurrence 1'), (rights[2], 'occurrence 2')], 'right-both-x10.png', cell_w=rights[1].width + 40)
    # each cell in its columns
    for occ in OCC:
        n = occ['n']
        z = image.crop(ZONE[n]).convert('RGB')
        z = z.resize((z.width * 3, z.height * 3), Image.LANCZOS)
        d = ImageDraw.Draw(z)
        x0, y0, x1, y1 = occ['cell_box']
        d.rectangle([(x0 - ZONE[n][0]) * 3, (y0 - ZONE[n][1]) * 3, (x1 - ZONE[n][0]) * 3 - 1, (y1 - ZONE[n][1]) * 3 - 1], outline=(255, 0, 0))
        a, b, c, e = occ['ink_box']
        d.rectangle([(a - ZONE[n][0]) * 3, (b - ZONE[n][1]) * 3, (c - ZONE[n][0]) * 3 - 1, (e - ZONE[n][1]) * 3 - 1], outline=(0, 90, 255))
        z.save(FIG / f'zone-occ{n}.png')
        print(f'zone-occ{n}.png', z.size)
    assert all((FIG / n).exists() for n in ('identity-sheet.png', 'identity-zoom-1.png', 'identity-zoom-2.png', 'right-occ1-x10.png', 'right-occ2-x10.png', 'right-both-x10.png'))


if __name__ == '__main__':
    main()
