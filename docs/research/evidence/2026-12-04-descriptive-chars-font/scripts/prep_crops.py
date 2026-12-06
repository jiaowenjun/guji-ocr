"""Cut each target's cell out of the original page scan and keep two files per target in
tools/fonts/sources/: <name>-scan-original.png (grey crop) and <name>-scan-mask.png (ink < 128,
frame／column lines and the neighbours' strokes taken out, components under 8 px removed — the
patcher's verify image). Also copies the grey crops to the scratch directory as checkpoint-A
queries and writes the crop record (crops.json).

    python3 prep_crops.py
The cell boxes are the survey's (tokens.json pixel_box, on the original page scan). Characters
fill their cells and the thin frame lines sit on or a few pixels inside that box, so the mask is
cleaned instead of shrinking the box. Every number below is assistant-decided:
- window: the cell box grown by 70% of the cell on each side;
- solid lines: horizontal／vertical runs at least 1.5 cell lengths long (gaps up to 16 px bridged)
  that pass within 20 px of a cell-box edge are frame or column lines and are dropped (1 px fringe);
- column segments: vertical runs at least 40 px long within 15 px of the left or right cell-box
  edge that reach into the cell's rows are the edge of a neighbour's enclosure or a broken column
  line and are dropped the same way (the cells' own long vertical strokes sit deeper inside);
- only components with ink 6 px or deeper inside the cell box belong to the character;
- the result is clipped to the cell box grown by 20 px, trimmed to the ink with a 3 px margin, and
  components under 8 px are dropped as specks;
- what the rules miss is listed per target in DROP_RECTS (page pixels), read off the kept mask.
The grey crop keeps the scan's own grey values of the kept ink (everything else is paper); the
untouched window around each cell, with the cell box (red) and the crop (blue) drawn, is kept
under the event's cells/ for comparison. Otsu's threshold of the window is recorded as a check on
the fixed 128. Every crop was looked at beside its window (crop_sheets.py).
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, EVID, SOURCES, SCRATCH, REPO

RAW = Path('/Volumes/WD-2T/guji-ocr')
GREY, SPECK, MARGIN = 128, 8, 3
GROW_WINDOW, LINE_RUN, LINE_GAP, ZONE, FRINGE = 0.7, 1.5, 16, 20, 1
SEGMENT, SEGMENT_BAND, CORE, GROW = 40, 15, 6, 20
# The survey's cell box of this token lies about 16 px lower than the printed cell (the 亠 of 亦 is
# above it): the top edge is moved up by 16 px (assistant-measured on the scan; cells/2ec1f.png).
BOX_FIX = {'p1057-0': (0, -16, 0, 0)}
# Ink the rules above miss, per target, as rectangles in page pixels (x0, y0, x1, y1 inclusive). Each was read
# off the kept mask's components beside the window (cells/<name>.png): the rounded top and a dot of the
# left neighbour's enclosure (@1708), broken dashes of an enclosure edge (@1945, @2289), and the bottom
# strokes of 埲 above the cell, touching the 亠 of the target (@1057).
DROP_RECTS = {
    'p1708-0': [(276, 2534, 314, 2615)],
    'p1945-0': [(1626, 1720, 1631, 1760)],
    'p2289-0': [(1235, 735, 1241, 775)],
    'p1057-0': [(798, 2196, 850, 2227)],
}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def otsu(window):
    hist = np.bincount(window.astype(int).ravel(), minlength=256).astype(float)
    total, w, m = hist.sum(), np.cumsum(hist), np.cumsum(hist * np.arange(256))
    best, value = None, -1.0
    for t in range(1, 255):
        if w[t] == 0 or w[t] == total:
            continue
        m0, m1 = m[t] / w[t], (m[-1] - m[t]) / (total - w[t])
        v = w[t] * (total - w[t]) * (m0 - m1) ** 2
        if v > value:
            best, value = t, v
    return best


def extract(image, box, extra_rects=()):
    """(grey crop, mask image, record) for one cell."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    wx0, wy0 = max(0, x0 - round(GROW_WINDOW * w)), max(0, y0 - round(GROW_WINDOW * h))
    wx1, wy1 = min(image.width, x1 + round(GROW_WINDOW * w)), min(image.height, y1 + round(GROW_WINDOW * h))
    window = np.asarray(image.crop((wx0, wy0, wx1, wy1)))
    ink = window < GREY
    cx0, cy0 = x0 - wx0, y0 - wy0
    # the cell box grown by GROW: where the character's ink may lie
    near = np.zeros_like(ink)
    near[max(0, cy0 - GROW):cy0 + h + GROW, max(0, cx0 - GROW):cx0 + w + GROW] = True
    # solid frame and column lines: long straight runs near the cell-box edges
    bridge = ndimage.binary_closing(ink, structure=np.ones((1, LINE_GAP + 1))) | ndimage.binary_closing(ink, structure=np.ones((LINE_GAP + 1, 1)))
    lines = (ndimage.binary_opening(bridge, structure=np.ones((1, round(LINE_RUN * w))))
             | ndimage.binary_opening(bridge, structure=np.ones((round(LINE_RUN * h), 1))))
    zone = np.zeros_like(ink)
    zone[:cy0 + ZONE] = True
    zone[cy0 + h - ZONE:] = True
    zone[:, :cx0 + ZONE] = True
    zone[:, cx0 + w - ZONE:] = True
    solid = lines & zone & near
    # column segments: a neighbour's enclosure edge or a broken column line beside the cell
    band = np.zeros_like(ink)
    band[:, max(0, cx0 - SEGMENT_BAND):cx0 + SEGMENT_BAND] = True
    band[:, max(0, cx0 + w - SEGMENT_BAND):cx0 + w + SEGMENT_BAND] = True
    segment = ndimage.binary_opening(ink, structure=np.ones((SEGMENT, 1))) & band
    segment[cy0 + h:] = False  # below the cell's rows nothing can be the character's anyway
    segment &= near
    extra = np.zeros_like(ink)
    for a, b, c, d in extra_rects:
        extra[max(0, b - wy0):d - wy0 + 1, max(0, a - wx0):c - wx0 + 1] = True
    extra &= ink
    drop = ndimage.binary_dilation(solid | segment | extra, structure=np.ones((2 * FRINGE + 1, 2 * FRINGE + 1)))
    clean = ink & ~drop
    # components that reach CORE px inside the cell box are the character's
    labels, _ = ndimage.label(clean, structure=np.ones((3, 3)))
    core = np.zeros_like(ink)
    core[cy0 + CORE:cy0 + h - CORE, cx0 + CORE:cx0 + w - CORE] = True
    inside = np.unique(labels[core & clean])
    char = np.isin(labels, inside[inside > 0]) & near
    dropped = int((clean & ~char).sum())
    if not char.any():
        raise ValueError('no ink left')
    labels2, count2 = ndimage.label(char, structure=np.ones((3, 3)))
    sizes2 = ndimage.sum(char, labels2, range(1, count2 + 1))
    specks = sorted(int(s) for s in sizes2 if s < SPECK)
    keep = np.isin(labels2, [i + 1 for i, s in enumerate(sizes2) if s >= SPECK])
    ys, xs = np.nonzero(keep)
    ex0, ey0, ex1, ey1 = xs.min() - MARGIN, ys.min() - MARGIN, xs.max() + MARGIN + 1, ys.max() + MARGIN + 1
    # the grey crop keeps the scan's own grey values of the character's ink; everything else is paper
    grey = np.where(char, window, 255).astype(np.uint8)
    original = Image.fromarray(grey[ey0:ey1, ex0:ex1])
    mask = keep[ey0:ey1, ex0:ex1]
    seg_cols = np.nonzero(segment.any(axis=0))[0]
    return original, Image.fromarray(np.where(mask, 0, 255).astype(np.uint8)), dict(
        cell_box=[int(v) for v in box], window_box=[wx0, wy0, wx1, wy1],
        ink_crop=[int(wx0 + ex0), int(wy0 + ey0), int(wx0 + ex1), int(wy0 + ey1)], crop_size=list(original.size),
        kept_px=int(keep.sum()), components=int((sizes2 >= SPECK).sum()), specks_removed_px=specks,
        solid_line_px_removed=int(solid.sum()),
        column_segments_removed_page_x=[[int(wx0 + seg_cols[0]), int(wx0 + seg_cols[-1])]] if len(seg_cols) else [],
        column_segments_px=int(segment.sum()), extra_rects_dropped=[[int(v) for v in rect] for rect in extra_rects],
        extra_ink_px=int(extra.sum()),
        other_ink_dropped_px=dropped, otsu_of_window=otsu(window))


def main():
    SCRATCH.joinpath('qA').mkdir(parents=True, exist_ok=True)
    EVID.joinpath('cells').mkdir(exist_ok=True)
    rows = {}
    for target in TARGETS:
        name = target['name']
        image = Image.open(RAW / target['image']).convert('L')
        fix = BOX_FIX.get(target['key'], (0, 0, 0, 0))
        survey_box = target['pixel_box']
        box = [survey_box[i] + fix[i] for i in range(4)]
        original, mask, record = extract(image, box, DROP_RECTS.get(target['key'], ()))
        record.update(survey_cell_box=survey_box, box_fix=list(fix))
        # evidence: the untouched window, the cell box (red) and the crop (blue)
        wx0, wy0, wx1, wy1 = record['window_box']
        view = image.crop((wx0, wy0, wx1, wy1)).convert('RGB')
        view = view.resize((view.width * 3, view.height * 3), Image.NEAREST)
        draw = ImageDraw.Draw(view)
        if fix != (0, 0, 0, 0):
            sx0, sy0, sx1, sy1 = survey_box
            draw.rectangle([(sx0 - wx0) * 3, (sy0 - wy0) * 3, (sx1 - wx0) * 3 - 1, (sy1 - wy0) * 3 - 1], outline=(255, 160, 0))
        x0, y0, x1, y1 = box
        draw.rectangle([(x0 - wx0) * 3, (y0 - wy0) * 3, (x1 - wx0) * 3 - 1, (y1 - wy0) * 3 - 1], outline=(255, 0, 0))
        ex0, ey0, ex1, ey1 = record['ink_crop']
        draw.rectangle([(ex0 - wx0) * 3, (ey0 - wy0) * 3, (ex1 - wx0) * 3 - 1, (ey1 - wy0) * 3 - 1], outline=(0, 90, 255))
        view.save(EVID / 'cells' / f'{name}.png')
        for suffix, pic in (('scan-original', original), ('scan-mask', mask)):
            path = SOURCES / f'{name}-{suffix}.png'
            if path.exists():
                raise SystemExit(f'{path} already exists')
            pic.save(path)
        original.save(SCRATCH / 'qA' / f'{name}.png')
        record.update(page_image=target['image'], page_image_bytes=(RAW / target['image']).stat().st_size,
                      scan_original=dict(path=str((SOURCES / f'{name}-scan-original.png').relative_to(REPO)),
                                         sha256=sha256(SOURCES / f'{name}-scan-original.png')),
                      scan_mask=dict(path=str((SOURCES / f'{name}-scan-mask.png').relative_to(REPO)),
                                     sha256=sha256(SOURCES / f'{name}-scan-mask.png')))
        rows[target['code']] = record
        print(target['key'], name, record['ink_crop'], record['crop_size'], 'kept', record['kept_px'], 'comps', record['components'],
              'solid', record['solid_line_px_removed'], 'segments', record['column_segments_removed_page_x'], record['column_segments_px'],
              'dropped', record['other_ink_dropped_px'], 'specks', len(record['specks_removed_px']), 'otsu', record['otsu_of_window'])
    EVID.joinpath('crops.json').write_text(json.dumps(dict(
        source='tokens.json pixel_box on the original page scan', grey_below=GREY, window_grow_cells=GROW_WINDOW,
        line_run_cells=LINE_RUN, line_gap_px=LINE_GAP, line_zone_px=ZONE, line_fringe_px=FRINGE, segment_len_px=SEGMENT,
        segment_band_px=SEGMENT_BAND, core_px=CORE, grow_px=GROW, margin_px=MARGIN, speck_below_px=SPECK,
        box_fix={k: list(v) for k, v in BOX_FIX.items()}, drop_rects={k: [list(x) for x in v] for k, v in DROP_RECTS.items()},
        targets=rows), ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    main()
