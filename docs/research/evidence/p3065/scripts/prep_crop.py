# -*- coding: utf-8 -*-
"""Cut the target's cell out of the original page scan: queries/scan-original.png (grey crop) and queries/scan-mask.png
(ink < 128; frame／column lines and the neighbours' strokes taken out, specks under 8 px), the record in <event>/crops.json and
the untouched window (cell box red, crop blue) in figures/p3065/cell.png. A replenishment keeps these two under tools/fonts/sources/
as the patcher's inputs; this event stopped at the same-form search, so they stay with the evidence only. The extraction rules are the 2026-12-04 batch's (prep_crops.extract, imported); the cell box
was measured by the assistant on the scan.

    var/venvs/scan-grid/bin/python prep_crop.py"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, PAGE_IMAGE, REPO, SOURCES, T, add_paths  # noqa: E402

add_paths()
import prep_crops as PC  # noqa: E402

BOX = (621, 2433, 720, 2523)
BOX_NOTE = ("x: the band's left minor column (621.15–719.58 of the page's grid); y: between the bottom ink of \U0000438E above (y 2419) and the top "
            "ink of the \U00023E75 cell below (y 2525); the character's ink is x 637–702, y 2443–2517")
POSITION = ('the small cell right of \U0000438E in the entry line 「切，\U00020024音\U0000438E。〈氵\U000262B4〉\U00023E75，」 of the \U00023E75 entry (band 5 counting the '
            'bands from the right at 0, left minor column; the headword, with the circled \U0000589E, fills the rows above and is centred on the band)')
INK_BOX = [637, 2443, 702, 2517]
RECORD_KEYS = ('window_box', 'ink_crop', 'crop_size', 'kept_px', 'components', 'specks_removed_px', 'solid_line_px_removed',
               'column_segments_removed_page_x', 'column_segments_px', 'extra_ink_px', 'other_ink_dropped_px', 'otsu_of_window')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    image = Image.open(PAGE_IMAGE).convert('L')
    original, mask, record = PC.extract(image, BOX)
    rec = dict(name=T['name'], page=T['page'], page_image=str(PAGE_IMAGE), page_image_sha256=sha(PAGE_IMAGE), box_note=BOX_NOTE,
               position=POSITION, ink_box_on_original=INK_BOX, **record)
    assert rec['cell_box'] == list(BOX)
    for suffix, pic in (('scan-original', original), ('scan-mask', mask)):
        path = EVID / 'queries' / f"{suffix}.png"                      # the sweep's query of checkpoint A is this same file
        if path.exists():                       # already cut with these rules: must be the same picture
            have = Image.open(path).convert('L')
            assert have.size == pic.size and np.array_equal(np.asarray(have), np.asarray(pic)), ('the kept crop differs', path)   # re-cutting gives the sweep's own query bytes
        else:
            pic.save(path)
        rec[suffix.replace('-', '_')] = dict(path=str(path.relative_to(REPO)), sha256=sha(path))
    (EVID / 'crops.json').write_text(json.dumps(rec, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    wx0, wy0, wx1, wy1 = record['window_box']
    view = image.crop((wx0, wy0, wx1, wy1)).convert('RGB')
    view = view.resize((view.width * 3, view.height * 3), Image.NEAREST)
    d = ImageDraw.Draw(view)
    x0, y0, x1, y1 = BOX
    d.rectangle([(x0 - wx0) * 3, (y0 - wy0) * 3, (x1 - wx0) * 3 - 1, (y1 - wy0) * 3 - 1], outline=(255, 0, 0))
    ex0, ey0, ex1, ey1 = record['ink_crop']
    d.rectangle([(ex0 - wx0) * 3, (ey0 - wy0) * 3, (ex1 - wx0) * 3 - 1, (ey1 - wy0) * 3 - 1], outline=(0, 90, 255))
    view.save(FIG / 'cell.png')
    a = original.convert('RGB').resize((original.width * 6, original.height * 6), Image.LANCZOS)
    b = mask.convert('RGB').resize((mask.width * 6, mask.height * 6), Image.NEAREST)
    sheet = Image.new('RGB', (a.width + b.width + 20, max(a.height, b.height)), (235, 235, 235))
    sheet.paste(a, (0, 0))
    sheet.paste(b, (a.width + 20, 0))
    sheet.save(FIG / 'crop-and-mask.png')
    print({k: rec[k] for k in ('cell_box', 'ink_crop', 'crop_size', 'kept_px', 'components', 'solid_line_px_removed', 'column_segments_px', 'other_ink_dropped_px', 'otsu_of_window')})


if __name__ == '__main__':
    main()
