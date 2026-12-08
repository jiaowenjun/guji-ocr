# -*- coding: utf-8 -*-
"""The print around the target on the original scan, with the target cells marked: the picture behind two statements of the
report — the headword is printed large in the second band from the right and the form stands three bands further left in the
running text of its entry, twice (so the draft's line break that cuts the second form is not a column break of the print);
and the right part of the form is the top component over ⿸丆工, not the near kin's enclosure over 土.

    var/venvs/scan-grid/bin/python print_views.py
Writes docs/research/figures/ue741/entry-context.jpg (the entry from its headword to the second form, ×1.2) and
cell-print-x8.png (the first cell's ink crop at ×8 beside the same cell's grey extraction)."""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, HEADWORD_POSITION, OCC, PAGE_IMAGE, REPO, T, load  # noqa: E402

ENTRY = (817, 690, 1600, 2915)            # page pixels: bands 4 to 1 (the form's band up to the headword's band)
SCALE = 1.2


def main():
    image = Image.open(PAGE_IMAGE).convert('L')
    FIG.mkdir(parents=True, exist_ok=True)
    grid = load('grid-3209.json')
    view = image.crop(ENTRY).convert('RGB')
    view = view.resize((int(view.width * SCALE), int(view.height * SCALE)), Image.LANCZOS)
    d = ImageDraw.Draw(view)

    def box(b, colour, width):
        d.rectangle([(b[0] - ENTRY[0]) * SCALE, (b[1] - ENTRY[1]) * SCALE, (b[2] - ENTRY[0]) * SCALE - 1, (b[3] - ENTRY[1]) * SCALE - 1], outline=colour, width=width)
    for occ in OCC:
        box(occ['cell_box'], (255, 0, 0), 3)
    band = grid['bands'][HEADWORD_POSITION['band']]
    y0, y1 = HEADWORD_POSITION['ink_box_y']
    box([band[0] + 6, y0 - 8, band[2] - 6, y1 + 8], (0, 90, 255), 3)        # the headword's cell: its band between the ink's top and bottom
    view.save(FIG / 'entry-context.jpg', quality=88)
    crop = load('crops.json')['occurrences'][0]
    x0, y0, x1, y1 = crop['ink_crop']
    pic = image.crop((x0, y0, x1, y1)).convert('RGB')
    pic = pic.resize((pic.width * 8, pic.height * 8), Image.LANCZOS)
    grey = Image.open(REPO / T['scan_original']).convert('RGB')
    grey = grey.resize((grey.width * 8, grey.height * 8), Image.LANCZOS)
    sheet = Image.new('RGB', (pic.width + grey.width + 24, max(pic.height, grey.height) + 8), (235, 235, 235))
    sheet.paste(pic, (8, 4))
    sheet.paste(grey, (pic.width + 16, 4))
    sheet.save(FIG / 'cell-print-x8.png')
    print('entry-context.jpg', view.size, '| cell-print-x8.png', sheet.size)


if __name__ == '__main__':
    main()
