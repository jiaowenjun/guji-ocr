# -*- coding: utf-8 -*-
"""Cut the printed cell of the target out of the original page scan and measure it there: the ink box is not typed but found
from the ink runs of its minor column (common.OCC names the band, the column and the row; the column's reading is checked
against them in audit_pre.py). The crop is <event>/queries/occ1-scan-original.png (the scan's grey values of the ink,
everything else paper) and occ1-scan-mask.png (ink under 128); these two are also the patcher's verify image
tools/fonts/sources/e742-scan-original.png and e742-scan-mask.png. The record is <event>/crops.json; the figures are
cell-occ1.png (the untouched window: ink box blue), crop-and-mask.png (×6) and zone-occ1.png (the two minor columns).

The crop rules are those of the 2026-12-08 page-3500 event (measure, cut_cell): the character's ink under 128 within the
ink box grown by 6 px, components under 8 px dropped, with assertions that nothing kept reaches the edge of that region and
that nothing of the scan's ink inside the ink box is missing. What the 2026-12-04 batch's rules (prep_crops.extract) would
give for the same ink is recorded beside them, not asserted either way.

    var/venvs/scan-grid/bin/python prep_crop.py"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, PAGE_IMAGE, REPO, SOURCES, T, OCC, add_paths  # noqa: E402

add_paths()
import prep_crops as PC  # noqa: E402

GREY, MIN_ROW_INK, MIN_RUN = 110, 2, 40          # ink threshold for measuring, ink pixels a scan row needs to count, the least height of a character's run
GROW = 6                                         # the ink box grows by this much: where the character's ink may lie
ROWS_PER_BAND = 24
COLUMN_READING = '奇字韻韻會補作 [the form] 劉子政集作瓥王逸楚辭章句'    # what the left minor column of band 7 reads below the headword, top-down (read on the scan: /tmp crops of 2026-12-08, zone-occ1.png)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def runs_along_y(ink):
    runs, start = [], None
    for i, v in enumerate(ink):
        if v and start is None:
            start = i
        elif not v and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(ink)))
    return runs


def measure(image, grid, occ):
    """the ink box of the occurrence on the page, from the ink of its minor column: the run whose centre lies in the named row"""
    b = grid['bands'][occ['band']]
    mid = (b[0] + b[2]) / 2
    pitch = (b[3] - b[1]) / ROWS_PER_BAND
    xs = (int(b[0]) + 6, int(mid) - 6) if occ['minor'] == 'left' else (int(mid) + 6, int(b[2]) - 6)
    ys = (int(b[1]) + 8, int(b[3]) - 8)
    a = np.asarray(image)[ys[0]:ys[1], xs[0]:xs[1]]
    rows = (a < GREY).sum(axis=1) >= MIN_ROW_INK
    chars = [(ys[0] + s, ys[0] + e) for s, e in runs_along_y(rows) if e - s >= MIN_RUN]        # ink runs from the top of the column (the headword's large cell among them)
    assert 91 < pitch < 94, pitch
    want = b[1] + (occ['row'] + 0.5) * pitch                                                      # the centre of the named row
    i = min(range(len(chars)), key=lambda k: abs((chars[k][0] + chars[k][1]) / 2 - want))
    assert abs((chars[i][0] + chars[i][1]) / 2 - want) < pitch * 0.35 and chars[i][1] - chars[i][0] < pitch * 0.95, (occ, chars)
    start, end = chars[i]
    above, below = chars[i - 1], chars[i + 1]
    # the ink's extent across, over the cell's rows and 60 px beyond the column on either side
    xa0 = max(0, xs[0] - 60)
    xa = np.asarray(image)[start:end, xa0:min(image.width, xs[1] + 60)]
    x_runs = [(xa0 + s, xa0 + e) for s, e in runs_along_y((xa < GREY).sum(axis=0) > 0)]
    mine = [r for r in x_runs if r[0] < xs[1] and r[1] > xs[0]]
    assert len(mine) == 1, ('the ink of the cell is not one run across', mine, x_runs)
    xi0, xi1 = mine[0]
    others = [r for r in x_runs if r is not mine[0]]
    gaps = dict(left=xi0 - max(r[1] for r in others if r[1] <= xi0), right=min(r[0] for r in others if r[0] >= xi1) - xi1,
                above=start - above[1], below=below[0] - end)
    assert min(gaps.values()) > GROW, ('a neighbour is closer than the ink box is grown', gaps)
    return dict(ink_on_page=[int(xi0), int(start), int(xi1), int(end)], column_runs=[[int(s), int(e)] for s, e in chars], gaps_to_neighbours_px=gaps,
                column_pitch_px=round(pitch, 1), neighbours_above_below=[[int(v) for v in above], [int(v) for v in below]],
                column_x_sampled=list(xs), column_mid_x=mid,
                position=f"band {occ['band']} counting the bands from the right at 0, {occ['minor']} minor column, small row {occ['row']} of the column counted from the top at 0; "
                         f"the column reads top-down: {COLUMN_READING}")


def cut_cell(image, ink_box):
    """the character's ink under 128 within the ink box grown by GROW: (grey crop, mask image, record)"""
    x0, y0, x1, y1 = ink_box
    wx0, wy0, wx1, wy1 = x0 - 30, y0 - 30, x1 + 30, y1 + 30
    window = np.asarray(image.crop((wx0, wy0, wx1, wy1)))
    raw = window < PC.GREY
    allowed = np.zeros(raw.shape, bool)
    allowed[y0 - GROW - wy0:y1 + GROW - wy0, x0 - GROW - wx0:x1 + GROW - wx0] = True
    labels, n = ndimage.label(raw & allowed, structure=np.ones((3, 3)))
    sizes = ndimage.sum(raw & allowed, labels, range(1, n + 1))
    keep = np.isin(labels, [i + 1 for i, s in enumerate(sizes) if s >= PC.SPECK])
    char = keep & allowed
    # nothing kept may reach the edge of the allowed region (a neighbour's stroke or a rule would come in there)
    edge = np.zeros(raw.shape, bool)
    edge[y0 - GROW - wy0:y1 + GROW - wy0, [x0 - GROW - wx0, x1 + GROW - wx0 - 1]] = True
    edge[[y0 - GROW - wy0, y1 + GROW - wy0 - 1], x0 - GROW - wx0:x1 + GROW - wx0] = True
    assert not (char & edge).any(), 'kept ink reaches the edge of the allowed region'
    inside = np.zeros(raw.shape, bool)
    inside[y0 - wy0:y1 - wy0, x0 - wx0:x1 - wx0] = True
    lost = (raw & inside) & ~char
    lab, m = ndimage.label(lost, structure=np.ones((3, 3)))
    lost_sizes = sorted(int(s) for s in ndimage.sum(lost, lab, range(1, m + 1))) if m else []
    assert all(s < PC.SPECK for s in lost_sizes), ('ink of the character inside its ink box is missing', lost_sizes[-5:])
    ys, xs = np.nonzero(char)
    ex0, ey0, ex1, ey1 = xs.min() - PC.MARGIN, ys.min() - PC.MARGIN, xs.max() + PC.MARGIN + 1, ys.max() + PC.MARGIN + 1
    grey = np.where(char, window, 255).astype('uint8')
    original = Image.fromarray(grey[ey0:ey1, ex0:ex1])
    mask = keep[ey0:ey1, ex0:ex1]
    return original, Image.fromarray(np.where(mask, 0, 255).astype('uint8')), dict(
        window_box=[wx0, wy0, wx1, wy1], ink_crop=[wx0 + int(ex0), wy0 + int(ey0), wx0 + int(ex1), wy0 + int(ey1)], crop_size=list(original.size),
        kept_px=int(keep.sum()), components=int((sizes >= PC.SPECK).sum()), specks_removed_px=sorted(int(s) for s in sizes if s < PC.SPECK),
        scan_ink_under_128_inside_the_ink_box=int((raw & inside).sum()), lost_inside_px=int(lost.sum()), otsu_of_window=int(PC.otsu(window)))


def batch_rules_for_the_record(image, ink_box):
    """what the 2026-12-04 batch's rules give for a cell box around this ink (the rules the earlier events used): kept, and lost inside the ink box"""
    x0, y0, x1, y1 = ink_box
    _original, mask, rec = PC.extract(image, (x0 - 10, y0 - 7, x1 + 10, y1 + 10))
    wx0, wy0 = rec['window_box'][0], rec['window_box'][1]
    win = np.asarray(image.crop(tuple(rec['window_box'])))
    kept = np.zeros(win.shape, bool)
    cx0, cy0 = rec['ink_crop'][0] - wx0, rec['ink_crop'][1] - wy0
    kept[cy0:cy0 + mask.height, cx0:cx0 + mask.width] = np.asarray(mask) == 0
    inside = np.zeros(win.shape, bool)
    inside[y0 - wy0:y1 - wy0, x0 - wx0:x1 - wx0] = True
    lost = (win < PC.GREY) & inside & ~kept
    lab, n = ndimage.label(lost, structure=np.ones((3, 3)))
    pieces = sorted(int(s) for s in ndimage.sum(lost, lab, range(1, n + 1))) if n else []
    return dict(cell_box=rec['cell_box'], kept_px=rec['kept_px'], lost_inside_the_ink_box_px=int(lost.sum()),
                lost_pieces_of_8_px_or_more=[s for s in pieces if s >= PC.SPECK], lost_pieces_under_8_px=len([s for s in pieces if s < PC.SPECK]))


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    (EVID / 'queries').mkdir(parents=True, exist_ok=True)
    grid = json.loads((EVID / 'grid-3569.json').read_text(encoding='utf-8'))
    image = Image.open(PAGE_IMAGE).convert('L')
    occ = OCC[0]
    m = measure(image, grid, occ)
    original, mask, record = cut_cell(image, m['ink_on_page'])
    kept = EVID / 'queries'
    for name, pic in (('occ1-scan-original.png', original), ('occ1-scan-mask.png', mask)):
        pic.save(kept / name)
    ink_crop = record['ink_crop']
    kept_extent = [ink_crop[0] + PC.MARGIN, ink_crop[1] + PC.MARGIN, ink_crop[2] - PC.MARGIN, ink_crop[3] - PC.MARGIN]
    assert all(abs(a - b) <= 2 for a, b in zip(kept_extent, m['ink_on_page'])), (kept_extent, m['ink_on_page'])      # measured under 110, cut under 128: the edges differ by a pixel or two
    record['batch_rules_would_give'] = batch_rules_for_the_record(image, m['ink_on_page'])
    rec = dict(n=1, name='occ1', page=T['page'], page_image=str(PAGE_IMAGE), page_image_sha256=sha(PAGE_IMAGE), **m, **record)
    # the patcher's verify image: the same two pictures under tools/fonts/sources/ (never written over a differing picture)
    sources = {}
    for suffix, pic in (('scan-original', original), ('scan-mask', mask)):
        path = SOURCES / f"{T['name']}-{suffix}.png"          # e742-scan-original.png, e742-scan-mask.png
        if path.exists():
            have = Image.open(path).convert('L')
            assert have.size == pic.size and np.array_equal(np.asarray(have), np.asarray(pic)), ('the kept verify image differs from this crop', str(path))
        else:
            pic.save(path)
        assert sha(path) == sha(kept / f'occ1-{suffix}.png')
        sources[f'{T["name"]}-{suffix}.png'] = dict(path=str(path.relative_to(REPO)), sha256=sha(path))
    assert sorted(sources) == sorted((Path(T['scan_original']).name, Path(T['scan_mask']).name))
    rec['scan_original'] = dict(path=str((kept / 'occ1-scan-original.png').relative_to(REPO)), sha256=sha(kept / 'occ1-scan-original.png'))
    rec['scan_mask'] = dict(path=str((kept / 'occ1-scan-mask.png').relative_to(REPO)), sha256=sha(kept / 'occ1-scan-mask.png'))
    # the untouched window with the ink box (blue)
    wx0, wy0, wx1, wy1 = record['window_box']
    view = image.crop((wx0, wy0, wx1, wy1)).convert('RGB').resize(((wx1 - wx0) * 3, (wy1 - wy0) * 3), Image.NEAREST)
    d = ImageDraw.Draw(view)
    a = m['ink_on_page']
    d.rectangle([(a[0] - wx0) * 3, (a[1] - wy0) * 3, (a[2] - wx0) * 3 - 1, (a[3] - wy0) * 3 - 1], outline=(0, 90, 255))
    view.save(FIG / 'cell-occ1.png')
    # the crop and its mask at ×6
    p = original.convert('RGB').resize((original.width * 6, original.height * 6), Image.LANCZOS)
    c = mask.convert('RGB').resize((mask.width * 6, mask.height * 6), Image.NEAREST)
    sheet = Image.new('RGB', (p.width + c.width + 20, max(p.height, c.height)), (235, 235, 235))
    sheet.paste(p, (0, 0))
    sheet.paste(c, (p.width + 20, 0))
    sheet.save(FIG / 'crop-and-mask.png')
    # both minor columns of the band around the cell (from the top of the band to the cell's row + 2)
    b = grid['bands'][occ['band']]
    zone = (int(b[0]) - 12, int(b[1]) - 6, int(b[2]) + 12, int(b[1] + (occ['row'] + 3) * m['column_pitch_px']))
    z = image.crop(zone).convert('RGB')
    z = z.resize((z.width * 3, z.height * 3), Image.LANCZOS)
    d = ImageDraw.Draw(z)
    d.rectangle([(a[0] - zone[0]) * 3 - 12, (a[1] - zone[1]) * 3 - 12, (a[2] - zone[0]) * 3 + 11, (a[3] - zone[1]) * 3 + 11], outline=(255, 0, 0), width=3)
    z.save(FIG / 'zone-occ1.png')
    out = dict(event=T['name'], page=T['page'], page_image=str(PAGE_IMAGE), page_image_sha256=sha(PAGE_IMAGE), target=T['code'], primary='occ1 (the patcher\'s verify image)',
               sources=sources,
               method="the ink box from the ink runs of the minor column (measure); the crop is the scan's ink under 128 within the ink box grown by 6 px (cut_cell) — the rules of the "
                      "2026-12-08 page-3500 event; what the 2026-12-04 batch's rules would give is recorded beside them",
               occurrences=[rec])
    (EVID / 'crops.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print({k: rec[k] for k in ('ink_on_page', 'gaps_to_neighbours_px', 'ink_crop', 'crop_size', 'kept_px', 'components', 'specks_removed_px', 'scan_ink_under_128_inside_the_ink_box', 'lost_inside_px', 'otsu_of_window', 'column_pitch_px')})
    print('batch rules would give:', rec['batch_rules_would_give'])
    print('column runs', rec['column_runs'][:8], '… | neighbours above/below', rec['neighbours_above_below'])


if __name__ == '__main__':
    main()
