# -*- coding: utf-8 -*-
"""The vendor's glyph of the same form (planef U+F7D39) as the app's font stack draws it at four sizes, beside the small
cell of the headword (plane2 U+23E75, the next cell of the print) and the first rough composition — a reading aid for the
user's decision; nothing is written to a font or a draft. → figures/p3065/vendor-glyph-sizes.png

    var/venvs/scan-grid/bin/python vendor_sizes.py"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, FONTS, T  # noqa: E402

LABEL = ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 20)


def render(font, ch, px):
    face = ImageFont.truetype(str(FONTS / font), px)
    im = Image.new('L', (int(px * 1.5), int(px * 1.5)), 255)
    ImageDraw.Draw(im).text((px * 0.25, px * 1.15), ch, font=face, fill=0, anchor='ls')
    return im


def main():
    items = [('planef U+F7D39', 'guji-planef.ttf', chr(T['vendor_cp'])), ('plane2 ' + T['headword_cp'], 'guji-plane2.ttf', T['headword'])]
    crop = Image.open(Path('/Users/jwj/workspace/guji-ocr') / T['scan_original']).convert('L')
    row_h, pad = 300, 40
    sizes = (220, 72, 40, 24)
    W = 300 + sum(int(px * 1.5) + pad for px in sizes) + pad * len(sizes) + 40
    sheet = Image.new('L', (W, row_h * len(items) + 80), 235)
    d = ImageDraw.Draw(sheet)
    x = 30
    d.text((x, 8), 'the carving', font=LABEL, fill=0)
    c = crop.resize((round(crop.width * 260 / crop.height), 260), Image.LANCZOS)
    sheet.paste(c, (x, 40))
    x += 300
    for px in sizes:
        d.text((x, 8), f'{px}px', font=LABEL, fill=0)
        x += int(px * 1.5) + pad
    for r, (name, font, ch) in enumerate(items):
        y = 40 + r * row_h
        x = 300
        for px in sizes:
            im = render(font, ch, px)
            sheet.paste(im, (x, y + (260 - im.height) // 2))
            x += int(px * 1.5) + pad
        d.text((x, y + 110), name, font=LABEL, fill=0)
    sheet.save(FIG / 'vendor-glyph-sizes.png')
    print('figures/p3065/vendor-glyph-sizes.png', sheet.size)


if __name__ == '__main__':
    main()
