# -*- coding: utf-8 -*-
"""The same-form candidate of checkpoint B, read part by part: planef U+F7D39 (rank 2 against the first rough composition,
1.97) against the target ⿰氵\\U000262B4. The spec (docs/font-replenishment-spec.md §3.1) stops a replenishment here: the
code point, the enlarged comparison and the distance go to the user, who decides between the vendor's code and a project
slot. Nothing here writes a font or a draft.

What is measured (the project's ruler: guji_pua_patch.norm_ink + chamfer; same-form glyphs measure 0.7–1.7):
- the whole glyph against the first rough composition (the sweep's number, computed again) and against the print mask;
- the right part of U+F7D39 (split off by connected components) against the plane2 font's own glyph of \\U000262B4,
  squeezed to the same width (the vendor sets a right part narrower than its standalone form);
- the left part against the standalone 氵 (U+6C35) of plane0.
Readings of the sheets are the assistant's.

    var/venvs/scan-grid/bin/python same_form.py
Writes <event>/same-form.json and figures/p3065/kin-1.png (print, candidate, the right part alone, the rough composition,
the nearest kin), kin-2.png (parts), planef-neighbourhood.png (the vendor code points around the candidate)."""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, FONTS, REPO, T  # noqa: E402

sys.path.insert(0, str(REPO / 'tools/fonts'))
from guji_pua_patch import chamfer, norm_ink  # noqa: E402

CANDIDATE = dict(font=T['vendor_font'], cp=T['vendor_cp'])
KIN = [('plane0 U+6E42 湂', 'guji-plane0.ttf', 0x6E42, '⿰氵咠: two mouths on top and an open 丂-like frame below — neither the net nor the mouth of the target'),
       ('plane2 U+23F22', 'guji-plane2.ttf', 0x23F22, '⿰氵⿱宀…: a roof on top, no net'),
       ('planef U+F0101', 'guji-planef.ttf', 0xF0101, '亻 on the left; the right part as in 湂')]
LABEL = ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 22)
PX = 880                                                   # 440 px per em on an 880 canvas


def ink(font, cp):
    face = ImageFont.truetype(str(FONTS / font), PX // 2)
    im = Image.new('L', (PX, PX), 255)
    ImageDraw.Draw(im).text((PX // 10, PX // 10 + PX * 0.43), chr(cp), font=face, fill=0, anchor='ls')
    return np.asarray(im) < 128


def box(a):
    ys, xs = np.where(a)
    return [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]


def split_parts(a):
    """the water and the right part of a ⿰氵X glyph by connected components: the components whose centre lies in the left
    40% of the glyph's width are the water (its rising stroke reaches under the right part, so no empty column separates them)"""
    from scipy import ndimage
    lab, n = ndimage.label(a, structure=np.ones((3, 3)))
    b = box(a)
    water, rest = [], []
    for i in range(1, n + 1):
        m = lab == i
        ys, xs = np.where(m)
        (water if xs.mean() < b[0] + 0.4 * (b[2] - b[0]) else rest).append(i)
    left = np.isin(lab, water)
    right = np.isin(lab, rest)
    return left, right, dict(water_components=len(water), right_components=len(rest))


def squeeze(a, w, h):
    """a cut of ink resized to w × h (dark ink on white)"""
    im = Image.fromarray(np.where(a, 0, 255).astype(np.uint8))
    return np.asarray(im.resize((w, h), Image.LANCZOS)) < 128


def iou(a, b):
    return round(float((a & b).sum() / (a | b).sum()), 4)


def tile_of(a, h, min_component=30):
    """the ink of a cut to its box and scaled to h pixels high (components under min_component px dropped as specks)"""
    from scipy import ndimage
    lab, n = ndimage.label(a, structure=np.ones((3, 3)))
    sizes = ndimage.sum(a, lab, range(1, n + 1))
    a = np.isin(lab, [i + 1 for i, v in enumerate(sizes) if v >= min_component]) if n else a
    b = box(a)
    im = Image.fromarray(np.where(a[b[1]:b[3], b[0]:b[2]], 0, 255).astype(np.uint8))
    k = h / im.height
    return im.resize((round(im.width * k), h), Image.LANCZOS)


def sheet(items, out, h, height):
    W = sum(i[1].width for i in items) + 30 * (len(items) + 1)
    im = Image.new('L', (W, height), 235)
    d = ImageDraw.Draw(im)
    x = 30
    for name, t in items:
        im.paste(t, (x, 20))
        d.multiline_text((x, 20 + h + 14), name, font=LABEL, fill=0, spacing=6)
        x += t.width + 30
    im.save(out)
    print(Path(out).name, im.size)


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    cand = ink(CANDIDATE['font'], CANDIDATE['cp'])
    left, right, split = split_parts(cand)
    right_b = box(right)
    water = ink('guji-plane0.ttf', 0x6C35)
    part = ink('guji-plane2.ttf', 0x262B4)
    pb = box(part)
    squeezed = squeeze(part[pb[1]:pb[3], pb[0]:pb[2]], right_b[2] - right_b[0], right_b[3] - right_b[1])
    rough = np.asarray(Image.open(EVID / 'queries' / 'rough-first.png').convert('L')) < 128
    mask = np.asarray(Image.open(REPO / T['scan_mask']).convert('L')) < 128
    rb, mb = box(rough), box(mask)
    c2 = box(cand)
    # the right part of U+F7D39 and the squeezed right part alone, on canvases of their own
    rec = dict(
        candidate=dict(code=f"U+{CANDIDATE['cp']:05X}", font=CANDIDATE['font'], found_by='checkpoint B (the first rough composition as query), rank 2 of 42,520',
                       sweep_score=1.97, contours=10, points=160, bounds=[35, -114, 1008, 824]),
        target=dict(ids=T['ids'], slot_not_opened=T['slot'], right_part='U+262B4 (plane2 font glyph, 8 contours)'),
        readings=dict(
            left='氵: a dot, a dot and the rising stroke — as the font draws the water on the left of its ⿰氵X compounds',
            top='罒: a box with two inner verticals (three cells), flat top — as the top of the plane2 \\U000262B4',
            middle='㇒ and ㇏ from one apex under the net, a horizontal bar from the ㇒ into the ㇏ — as the middle of \\U000262B4',
            bottom='口 — as the bottom of \\U000262B4',
            verdict='same form as ⿰氵' + '\\U000262B4: every part and the structure agree; proportions and stroke shapes differ only as one typeface\'s compounds do'),
        measurements=dict(
            whole_against_rough=dict(chamfer=round(float(chamfer(norm_ink(cand[c2[1]:c2[3], c2[0]:c2[2]]), norm_ink(rough[rb[1]:rb[3], rb[0]:rb[2]]))), 3)),
            whole_against_print=dict(chamfer=round(float(chamfer(norm_ink(cand[c2[1]:c2[3], c2[0]:c2[2]]), norm_ink(mask[mb[1]:mb[3], mb[0]:mb[2]]))), 3),
                                 note='woodblock against type: only a trip-wire, not evidence of identity'),
            split=dict(**split, rule='connected components: centre in the left 40% of the glyph width = water', left_box=box(left)),
            **{'right_part_against_plane2_U+262B4_squeezed': dict(
                box=right_b, size=[right_b[2] - right_b[0], right_b[3] - right_b[1]], standalone_size=[pb[2] - pb[0], pb[3] - pb[1]],
                width_ratio=round((right_b[2] - right_b[0]) / (pb[2] - pb[0]), 3),
                chamfer=round(float(chamfer(norm_ink(right[right_b[1]:right_b[3], right_b[0]:right_b[2]]), norm_ink(squeezed))), 3),
                iou=iou(right[right_b[1]:right_b[3], right_b[0]:right_b[2]], squeezed))},
            **{'left_part_against_plane0_standalone_water': dict(
                chamfer=round(float(chamfer(norm_ink(left), norm_ink(water))), 3),
                note='the standalone 氵 is not squeezed: a reading aid only')}))
    (EVID / 'same-form.json').write_text(json.dumps(rec, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    h = 560
    crop = Image.open(REPO / T['scan_original']).convert('L')
    crop = crop.resize((round(crop.width * h / crop.height), h), Image.LANCZOS)
    crop = crop.crop(crop.point(lambda v: 255 if v > 200 else 0).getbbox())
    items = [('原刻 @3065', crop),
             ('planef U+F7D39', tile_of(cand, h)),
             ('its right part', tile_of(right, h)),
             ('plane2 U+262B4\nsqueezed to the same width', tile_of(squeezed, h)),
             ('first rough composition\n(the checkpoint-B query)', tile_of(rough, h))]
    sheet(items, FIG / 'kin-1.png', h, h + 150)
    items = [(name, tile_of(ink(font, cp), h)) for name, font, cp, _ in KIN]
    sheet([('原刻 @3065', crop), ('planef U+F7D39', tile_of(cand, h))] + items, FIG / 'kin-2.png', h, h + 150)
    # the vendor code points around the candidate: what the vendor filed next to it
    face = ImageFont.truetype(str(FONTS / 'guji-planef.ttf'), 200)
    small = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 16)
    tiles = []
    for cp in range(0xF7D2C, 0xF7D48):
        im = Image.new('L', (240, 240), 255)
        ImageDraw.Draw(im).text((120, 128), chr(cp), font=face, fill=0, anchor='mm')
        tiles.append((f'U+{cp:05X}' + ('  ←' if cp == CANDIDATE['cp'] else ''), im))
    cols = 7
    rows = (len(tiles) + cols - 1) // cols
    im = Image.new('L', (cols * 240, rows * 272), 235)
    d = ImageDraw.Draw(im)
    for i, (name, t) in enumerate(tiles):
        x, y = (i % cols) * 240, (i // cols) * 272
        im.paste(t, (x, y))
        d.text((x + 50, y + 244), name, font=small, fill=0)

    im.save(FIG / 'planef-neighbourhood.png')
    print('measurements', json.dumps(rec['measurements'], ensure_ascii=False))


if __name__ == '__main__':
    main()
