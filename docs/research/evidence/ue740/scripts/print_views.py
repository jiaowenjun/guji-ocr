# -*- coding: utf-8 -*-
"""The print around the target on the original scan, with the target cell marked: the picture behind two statements of the
report — the headword's band has 【集韻】汶或从 in its right minor column and the target cell at the top of its left minor
column (so the station's line break is the print's column break), and the left part of the target is 氏, not 氐.

    var/venvs/scan-grid/bin/python print_views.py
Writes docs/research/figures/ue740/entry-context.jpg (the entry and its neighbours, ×2.2) and cell-print-x8.png (the
target's ink crop at ×8 beside the same cell's grey extraction). The two figures page-context.jpg and print-x14.png that
an earlier scratch run left in the figure directory had no script behind them and were removed on 2026-12-07."""
from PIL import Image, ImageDraw

from common import FIG, PAGE_IMAGE, REPO, T  # noqa: E402  (import via sys.path set by the caller)

ENTRY = (1180, 900, 1530, 1560)
CELL = (1280, 1127, 1385, 1222)


def main():
    image = Image.open(PAGE_IMAGE).convert('L')
    FIG.mkdir(parents=True, exist_ok=True)
    view = image.crop(ENTRY).convert('RGB')
    view = view.resize((int(view.width * 2.2), int(view.height * 2.2)), Image.LANCZOS)
    d = ImageDraw.Draw(view)
    x0, y0, x1, y1 = CELL
    d.rectangle([(x0 - ENTRY[0]) * 2.2, (y0 - ENTRY[1]) * 2.2, (x1 - ENTRY[0]) * 2.2 - 1, (y1 - ENTRY[1]) * 2.2 - 1], outline=(255, 0, 0), width=2)
    view.save(FIG / 'entry-context.jpg', quality=90)
    crop = image.crop((1297, 1137, 1374, 1216)).convert('RGB')                 # the ink crop of crops.json
    crop = crop.resize((crop.width * 8, crop.height * 8), Image.LANCZOS)
    grey = Image.open(REPO / T['scan_original']).convert('RGB')
    grey = grey.resize((grey.width * 8, grey.height * 8), Image.LANCZOS)
    sheet = Image.new('RGB', (crop.width + grey.width + 24, max(crop.height, grey.height) + 8), (235, 235, 235))
    sheet.paste(crop, (8, 4))
    sheet.paste(grey, (crop.width + 16, 4))
    sheet.save(FIG / 'cell-print-x8.png')
    for name in ('page-context.jpg', 'print-x14.png'):
        p = FIG / name
        if p.exists():
            p.unlink()
            print('removed (no script behind it):', name)
    print('entry-context.jpg', view.size, '| cell-print-x8.png', sheet.size)


if __name__ == '__main__':
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    main()
