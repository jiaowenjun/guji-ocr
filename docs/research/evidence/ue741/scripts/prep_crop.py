# -*- coding: utf-8 -*-
"""Cut the two printed cells of the target out of the original page scan: per occurrence <occ>-scan-original.png (grey
crop) and <occ>-scan-mask.png (ink < 128; frame／column lines and the neighbours' strokes taken out, specks under 8 px
removed), kept under <event>/queries/; the first occurrence is also the patcher's verify image tools/fonts/sources/
e741-scan-original.png and e741-scan-mask.png. The record is <event>/crops.json; the untouched window (cell box red, crop
blue) is figures/ue741/cell-occ1.png, cell-occ2.png, both crops beside their masks in crop-and-mask.png. The extraction
rules are the 2026-12-04 batch's (prep_crops.extract, imported); the cell boxes were measured by the assistant on the scan
(common.OCC). The same-form search ran on these crops, so the script does not write over a differing picture: it asserts
that what the rules give is the picture that was searched.

    var/venvs/scan-grid/bin/python prep_crop.py"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, PAGE_IMAGE, REPO, SOURCES, T, OCC, add_paths  # noqa: E402

add_paths()
import prep_crops as PC  # noqa: E402

RECORD_KEYS = ('window_box', 'ink_crop', 'crop_size', 'kept_px', 'components', 'specks_removed_px', 'solid_line_px_removed',
               'column_segments_removed_page_x', 'column_segments_px', 'extra_ink_px', 'other_ink_dropped_px', 'otsu_of_window')
BOX_NOTE = {
    1: "x: the right minor column of band 4 (the band's box is x 827–1017 by the page's grid; the column's ink runs x 927–1004), so that the "
       "character's ink (x 921–1002) stays outside the 15-unit column-segment bands of the extraction rules; y: between the bottom ink of 非 "
       "above (y 2154) and the top ink of 俗 below (y 2271); the character's ink is y 2177–2253",
    2: "x: the left minor column of band 4 (the column's ink runs x 829–906; the character's ink x 827–904); y: between the bottom ink of 作 "
       "above (y 878) and the top ink of 正 below (y 995); the character's ink is y 899–972",
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def same_picture(path, pic):
    """the kept file must be this picture"""
    have = Image.open(path).convert('L')
    assert have.size == pic.size and np.array_equal(np.asarray(have), np.asarray(pic)), ('the kept crop differs from what the rules give', str(path))


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    image = Image.open(PAGE_IMAGE).convert('L')
    records, crops = [], {}
    for occ in OCC:
        n = occ['n']
        original, mask, record = PC.extract(image, tuple(occ['cell_box']))
        assert record['cell_box'] == occ['cell_box']
        assert [record['ink_crop'][0] + PC.MARGIN, record['ink_crop'][1] + PC.MARGIN, record['ink_crop'][2] - PC.MARGIN, record['ink_crop'][3] - PC.MARGIN] == occ['ink_box']
        kept = EVID / 'queries'
        same_picture(kept / f'occ{n}-scan-original.png', original)
        same_picture(kept / f'occ{n}-scan-mask.png', mask)
        rec = dict(n=n, name=f"occ{n}", page=T['page'], page_image=str(PAGE_IMAGE), page_image_sha256=sha(PAGE_IMAGE), box_note=BOX_NOTE[n],
                   position=(f"band {occ['band']} counting the bands from the right at 0, {occ['minor']} minor column, small row {occ['row']} of the column "
                             f"counted from the top at 0; the column reads top-down: " + ('音各互見也分爲二字者非正字通云同 [the form] 俗省考說文古㷢'
                                                                                       if n == 1 else '不作 [the form] 正字通亦非')),
                   ink_box_on_original=occ['ink_box'], **record)
        rec['scan_original'] = dict(path=str((kept / f'occ{n}-scan-original.png').relative_to(REPO)), sha256=sha(kept / f'occ{n}-scan-original.png'))
        rec['scan_mask'] = dict(path=str((kept / f'occ{n}-scan-mask.png').relative_to(REPO)), sha256=sha(kept / f'occ{n}-scan-mask.png'))
        records.append(rec)
        crops[n] = (original, mask, record)
        # the untouched window with the cell box (red) and the crop (blue)
        wx0, wy0, wx1, wy1 = record['window_box']
        view = image.crop((wx0, wy0, wx1, wy1)).convert('RGB')
        view = view.resize((view.width * 3, view.height * 3), Image.NEAREST)
        d = ImageDraw.Draw(view)
        x0, y0, x1, y1 = occ['cell_box']
        d.rectangle([(x0 - wx0) * 3, (y0 - wy0) * 3, (x1 - wx0) * 3 - 1, (y1 - wy0) * 3 - 1], outline=(255, 0, 0))
        ex0, ey0, ex1, ey1 = record['ink_crop']
        d.rectangle([(ex0 - wx0) * 3, (ey0 - wy0) * 3, (ex1 - wx0) * 3 - 1, (ey1 - wy0) * 3 - 1], outline=(0, 90, 255))
        view.save(FIG / f'cell-occ{n}.png')
    # the first occurrence is the patcher's verify image
    for suffix, i in (('scan-original', 0), ('scan-mask', 1)):
        path = SOURCES / f"{T['name']}-{suffix}.png"
        if path.exists():
            same_picture(path, crops[1][i])
        else:
            crops[1][i].save(path)
        assert sha(path) == records[0][suffix.replace('-', '_')]['sha256']
    # both crops beside their masks (×6)
    parts = []
    for n in (1, 2):
        original, mask = crops[n][0], crops[n][1]
        a = original.convert('RGB').resize((original.width * 6, original.height * 6), Image.LANCZOS)
        b = mask.convert('RGB').resize((mask.width * 6, mask.height * 6), Image.NEAREST)
        parts += [a, b]
    sheet = Image.new('RGB', (sum(p.width for p in parts) + 20 * (len(parts) - 1), max(p.height for p in parts)), (235, 235, 235))
    x = 0
    for p in parts:
        sheet.paste(p, (x, 0))
        x += p.width + 20
    sheet.save(FIG / 'crop-and-mask.png')
    out = dict(event=T['name'], page=T['page'], page_image=str(PAGE_IMAGE), page_image_sha256=sha(PAGE_IMAGE), primary='occ1 (the patcher\'s verify image)',
               sources={k: dict(path=str((SOURCES / k).relative_to(REPO)), sha256=sha(SOURCES / k)) for k in (Path(T['scan_original']).name, Path(T['scan_mask']).name)},
               occurrences=records)
    (EVID / 'crops.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    for rec in records:
        print(rec['n'], {k: rec[k] for k in ('cell_box', 'ink_crop', 'crop_size', 'kept_px', 'components', 'solid_line_px_removed', 'column_segments_px', 'other_ink_dropped_px', 'otsu_of_window')})


if __name__ == '__main__':
    main()
