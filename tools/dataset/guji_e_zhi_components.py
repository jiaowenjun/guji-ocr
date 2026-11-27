#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rebuild U+E71F ⿰咢卪 from small-font components.

The form the woodblock of @742 prints in the 卾 entry after 亦作 (「【集韻】逆各切，音諤。口中上卾
也。亦作X。與从邑作鄂者別。」). The station and ctext print it as the description 〈咢卪〉; the user
gave its make: the left half of 卾 and the right half of 卵.

Both donors are in plane0. 卾 U+537E is written here as a 咢 with six contours (two 口 with their
holes, 亏 with its hole) and a seventh contour on the right (a 卩 with a dot, drawn as the headword
itself is); 卵 U+5375 is written as a 𠂑 with two contours on the left and, on the right, a 卩 with
its hook and a short slanting stroke inside. Which contours are which is derived and asserted: in
each donor the right half is the contour holding the rightmost point plus, in 卵, every contour
lying inside it; the other contours must end before it begins.

The left half stays where it is in 卾. The right half of 卵 keeps its size and stands where the
right half of 卾 stands: its base on that half's base, its left edge on that half's left edge (the
gap to the 咢 is then the gap 卾 keeps). The whole is scaled alike as far as it takes to sit in the
em, centred on the axis with its base on −120.

Default checks the frozen recipe without writing a font. --write-recipe writes the authoring
JSON; production insertion uses guji_pua_patch.py. --query DIR renders the rough composition for
the same-form search. --preview draws the figures. --calibrate records scan-distance controls.
None of these writes a font.
"""
import argparse
import copy
import hashlib
import json
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.misc.transform import Transform
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

from guji_bu_jiong_wen_components import label_font
from guji_bu_ri_stack_components import _outline, contour_counts, scratch_with, take
from guji_ge_bi_components import _distance
from guji_songti_components import bbox, contours, moved
from guji_yun_mu_components import label

ROOT = Path(__file__).resolve().parents[2]
FONT0 = ROOT / 'guji-preview-grid/public/fonts/guji-plane0.ttf'
EVIDENCE = ROOT / 'docs/research/evidence/e71f'
FIGURES = ROOT / 'docs/research/figures/e71f'
RECIPE = ROOT / 'tools/dataset/font-sources/e71f-songti-v1.json'
SCAN = ROOT / 'tools/dataset/font-sources/e71f-scan-original.png'
MASK = ROOT / 'tools/dataset/font-sources/e71f-scan-mask.png'
CP = 0xE71F
IDS = '⿰咢卪'
E_CHAR, E_CP = '卾', '537E'       # the left half: its 咢
LUAN_CHAR, LUAN_CP = '卵', '5375'  # the right half: its 卪
NEAR = (('咢', '54A2'), ('卪', '536A'), ('卩', '5369'), ('鄂', '9102'))
HEADWORD, HEADWORD_CP = '卾', '537E'
AXIS = 512.0          # the ink of the glyph is centred on this in the em
BASE = -120.0         # the base of 卵 in plane0: the feet of the glyph end here
HALF_WIDTH = 490.0    # the ink stays within this distance of the axis
MIN_HALF_GAP = 5.0    # the two halves do not touch
GATE = 4.5
COLORS = ['#2563a6', '#d43a2f', '#e08a00']
IDS_NOTE = (
    '本地 CHISE 快照里没有 IDS 为 ⿰咢卪 的编码字，也没有任何含 咢卪 的 IDS。卾 U+537E 的 IDS 是 ⿰咢卩、卵 U+5375 是 ⿰𠂑卪、卪 U+536A 是 ⿻卩丶；'
    '含 ⿰咢 的 13 个编码字（㓵、卾、覨、鄂、顎、颚、鶚、鹗、𠤁、𦽺、𨜝、𩀇、𭋍）右半都不是卪。'
    '站方与 ctext 把它写成描述式〈咢卪〉；用户给出构形：「取卾字的左半边为左侧部件，取卵字的右半边为右侧部件」。'
    '小字 plane0 里的 卾 本身画成「咢＋带点的卩」（点小而靠下、与外框相连），与目标只差右半的点：目标是卵的右半（一道短斜竖、卩较宽）。'
)


def compiled_sha(font, ch):
    name = font.getBestCmap()[ord(ch)]
    return hashlib.sha256(font['glyf'][name].compile(font['glyf'])).hexdigest()


def rebuilds(font, ch):
    """The donor rebuilt from its contours is the glyph in the font, TrueType hinting apart:
    the pipeline that carries contours into the new glyph is proven faithful for this donor."""
    pen = TTGlyphPen(None)
    for r in contours(font, ch):
        r.replay(pen)
    glyph = pen.glyph()
    glyph.recalcBounds(font['glyf'])
    stored = copy.deepcopy(font['glyf'][font.getBestCmap()[ord(ch)]])
    stored.program.fromBytecode([])
    if glyph.compile(font['glyf']) != stored.compile(font['glyf']):
        raise ValueError(f'{ch} does not rebuild from its contours: the outline differs')


def verify_donors(font0, frozen=None):
    """The donor hashes as they are in the font, after the rebuild check of both donors."""
    if font0['head'].unitsPerEm != 1024:
        raise ValueError('Expected a 1024-unit Songti font')
    hashes = {E_CP: compiled_sha(font0, E_CHAR), LUAN_CP: compiled_sha(font0, LUAN_CHAR)}
    rebuilds(font0, E_CHAR)
    rebuilds(font0, LUAN_CHAR)
    if frozen is not None and hashes != frozen:
        raise ValueError('A donor changed since the recipe was frozen; review the source contours')
    return hashes


def frozen_hashes(recipe):
    return recipe['donor_glyph_sha256']


def split(font0, char, cp, left_points, right_with_inner):
    """A left-right donor cut in halves: the right half is the contour holding the rightmost
    point plus (when the donor has strokes inside it) every contour lying inside that contour;
    the left half is every other contour, each of which must end before the right half begins."""
    recs = contours(font0, char)
    boxes = [bbox(r) for r in recs]
    right_i = [i for i, b in enumerate(boxes) if b[2] == max(x[2] for x in boxes)]
    if len(recs) != len(left_points) + 1 + (1 if right_with_inner else 0) or len(right_i) != 1:
        raise ValueError(f'{char} does not have the {len(left_points) + 1 + int(right_with_inner)} contours expected, or no single rightmost one')
    r = right_i[0]
    rb = boxes[r]
    inner = [i for i, b in enumerate(boxes) if i != r and rb[0] < b[0] and b[2] < rb[2] and rb[1] < b[1] and b[3] < rb[3]]
    left = [i for i in range(len(recs)) if i not in inner and i != r]
    if len(inner) != (1 if right_with_inner else 0):
        raise ValueError(f'{char}: {len(inner)} contours lie inside the rightmost one, not {int(right_with_inner)}')
    if any(boxes[i][2] >= rb[0] for i in left):
        raise ValueError(f'{char}: a contour of the left half reaches into the right half')
    counts = [len(recs[i].value) for i in left]
    if counts != left_points:
        raise ValueError(f'{char}: the left half is {counts} segments by contour, not {left_points}')
    return recs, left, [r] + inner, {'char': char, 'cp': f'U+{cp}', 'contours': len(recs),
                                     'boxes': [[round(v, 1) for v in b] for b in boxes], 'segments': [len(x.value) for x in recs],
                                     'left': left, 'right': [r] + inner, 'right_box': [round(v, 1) for v in rb],
                                     'left_box': [round(min(boxes[i][0] for i in left), 1), round(min(boxes[i][1] for i in left), 1),
                                                  round(max(boxes[i][2] for i in left), 1), round(max(boxes[i][3] for i in left), 1)]}


def pieces(font0):
    """(left half of 卾, right half of 卵, facts)."""
    e, e_left, _e_right, e_facts = split(font0, E_CHAR, E_CP, [20, 19, 31, 5, 5, 9], False)
    luan, _luan_left, luan_right, luan_facts = split(font0, LUAN_CHAR, LUAN_CP, [35, 8], True)
    # the left half of 卾 is a 咢: two 口 (each with a hole inside) over a 亏 that holds a hole and the lowest point
    eb = [bbox(e[i]) for i in e_left]
    small = [i for i in e_left if len(e[i].value) == 5]
    big = [i for i in e_left if len(e[i].value) != 5]
    holes_inside = lambda hole, box: box[0] < bbox(e[hole])[0] and bbox(e[hole])[2] < box[2] and box[1] < bbox(e[hole])[1] and bbox(e[hole])[3] < box[3]
    if (len(small) != 2 or len(big) != 4 or sum(any(holes_inside(h, bbox(e[b])) for b in big) for h in small) != 2
            or sum(1 for b in big if bbox(e[b])[1] == min(x[1] for x in eb)) != 1):
        raise ValueError('The left half of 卾 is not two 口 over a 亏')
    facts = {'left': e_facts, 'right': luan_facts,
             'e_right_half_for_comparison': _e_right,
             'the_headword_as_printed': 'in plane0 the right half of 卾 is a 卩 with a small dot low inside it, joined to the outline: the headword itself is printed as ⿰咢卪-like',
             'the_inner_stroke_of_卵': 'the contour inside the right half of 卵 is a short slanting stroke in the middle of the 卩'}
    return [e[i] for i in e_left], [luan[i] for i in luan_right], facts


def placement(left, right, facts):
    """([(contour, affine)] × 8, facts): native donor coordinates into the glyph's. The left half
    stays where 卾 has it; the right half of 卵 keeps its size and takes the place of the right
    half of 卾 (base on base, left edge on left edge). Then one scale for the whole, as far as it
    takes to keep the ink within HALF_WIDTH of the axis; centred, the base on BASE."""
    er, lr = facts['left']['right_box'], facts['right']['right_box']
    right_at = Transform(1, 0, 0, 1, er[0] - lr[0], er[1] - lr[1])
    placed = [(rec, Transform()) for rec in left] + [(rec, right_at) for rec in right]
    boxes = [bbox(moved(rec, tf)) for rec, tf in placed]
    x0, x1 = min(b[0] for b in boxes), max(b[2] for b in boxes)
    scale = min(1.0, 2 * HALF_WIDTH / (x1 - x0))
    shift_x = AXIS - scale * (x0 + x1) / 2
    y0 = min(b[1] for b in boxes)
    shift_y = BASE - scale * y0
    placed = [(rec, Transform(scale, 0, 0, scale, shift_x, shift_y).transform(tf)) for rec, tf in placed]
    boxes = [bbox(moved(rec, tf)) for rec, tf in placed]
    layout = {'left_half': 'the six contours of the 咢 of 卾, where 卾 has them',
              'right_half': 'the right half of 卵 at its own size, on the place of the right half of 卾: base on base, left edge on left edge',
              'right_shift_native': [round(v, 2) for v in (er[0] - lr[0], er[1] - lr[1])],
              'gap_between_the_halves_native': round(er[0] - facts['left']['left_box'][2], 2),
              'common': [round(scale, 4)], 'shift': [round(shift_x, 2), round(shift_y, 2)],
              'ink_box': [round(min(b[0] for b in boxes), 2), round(min(b[1] for b in boxes), 2), round(max(b[2] for b in boxes), 2), round(max(b[3] for b in boxes), 2)],
              'right_top_below_left_top': round(max(b[3] for b in boxes[:6]) - max(b[3] for b in boxes[6:]), 2),
              'right_base_below_left_base': round(min(b[1] for b in boxes[:6]) - min(b[1] for b in boxes[6:]), 2)}
    return placed, layout


def build(font0):
    """The glyph, its parts as recipe components, the inventory facts, the layout facts, and the
    distance between the two halves."""
    verify_donors(font0)
    left, right, facts = pieces(font0)
    placed, layout = placement(left, right, facts)
    recs = {E_CHAR: contours(font0, E_CHAR), LUAN_CHAR: contours(font0, LUAN_CHAR)}
    plan = [
        (E_CHAR, facts['left']['left'], placed[:6], '左半（卾的咢：两个口与亏）', COLORS[0]),
        (LUAN_CHAR, [facts['right']['right'][0]], placed[6:7], '右半（卵的卩带钩）', COLORS[1]),
        (LUAN_CHAR, [facts['right']['right'][1]], placed[7:8], '右半里的短斜竖（卵的）', COLORS[2]),
    ]
    parts, pen = [], TTGlyphPen(None)
    for char, indices, placed_i, role, color in plan:
        if [bbox(rec) for rec, _tf in placed_i] != [bbox(recs[char][i]) for i in indices]:
            raise ValueError(f'{char}: the contours placed are not contours {indices} of the donor')
        transforms = [tf for _rec, tf in placed_i]
        if any(tf.xx * tf.yy - tf.xy * tf.yx <= 0 for tf in transforms):
            raise ValueError('Reflected source component')
        source = take(recs[char], indices)
        result = RecordingPen()
        for rec, tf in placed_i:
            moved(rec, tf).replay(result)
        result.replay(pen)
        src, dst = SVGPathPen(None), SVGPathPen(None)
        source.replay(src)
        result.replay(dst)
        parts.append({'source_char': char, 'codepoint': f'U+{ord(char):X}', 'source_font': 'guji-plane0.ttf',
                      'contours': list(indices), 'role': role, 'color': color,
                      'source_bounds': list(bbox(source)), 'bounds': list(bbox(result)),
                      'transform': list(transforms[0]) if len(transforms) == 1 else None, 'transforms': [list(tf) for tf in transforms],
                      'extraction': 'complete contours; one positive affine per contour (the left half: none beyond the common scale); no trimming, mirroring, redrawing or union',
                      'source_path': src.getCommands(), 'path': dst.getCommands()})
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    ends = list(glyph.endPtsOfContours)
    counts = [ends[0] + 1] + [ends[i] - ends[i - 1] for i in range(1, len(ends))]
    alone = []
    for p in parts:
        for k, tf in zip(p['contours'], p['transforms']):
            alone += contour_counts([recs[p['source_char']][k]], [0], Transform(*tf))
    if glyph.numberOfContours != 8 or counts != alone:
        raise ValueError(f'8 contours were taken and the glyph has {glyph.numberOfContours}; points per contour {counts} against {alone}')
    if abs(glyph.yMax - layout['ink_box'][3]) > 0.5 or glyph.xMin < AXIS - HALF_WIDTH - 0.5 or glyph.xMax > AXIS + HALF_WIDTH + 0.5:
        raise ValueError('The glyph does not sit where the layout says')
    left_ink = [moved(rec, tf) for rec, tf in placed[:6]]
    right_ink = [moved(rec, tf) for rec, tf in placed[6:]]
    gap = min(_distance(a, b) for a in left_ink for b in right_ink)
    if gap < MIN_HALF_GAP * layout['common'][0]:
        raise ValueError(f'The two halves touch or overlap: {gap:.2f}')
    layout['gap_between_the_halves'] = round(gap, 2)
    return (glyph, parts, facts, layout,
            {'half_gap': round(gap, 2),
             'left_box': [round(min(bbox(r)[0] for r in left_ink), 2), round(min(bbox(r)[1] for r in left_ink), 2), round(max(bbox(r)[2] for r in left_ink), 2), round(max(bbox(r)[3] for r in left_ink), 2)],
             'right_box': [round(min(bbox(r)[0] for r in right_ink), 2), round(min(bbox(r)[1] for r in right_ink), 2), round(max(bbox(r)[2] for r in right_ink), 2), round(max(bbox(r)[3] for r in right_ink), 2)]})


def make_recipe(font0, hashes):
    glyph, parts, facts, layout, dist = build(font0)
    return {
        'schema': 2, 'scheme': 'compose',
        'construction': 'left-half-of-u537e-and-right-half-of-u5375',
        'revision': 1,
        'description': (f'U+{CP:04X}：康熙 @742 卾条「【集韻】逆各切，音諤。口中上卾也。亦作X。與从邑作鄂者別。」里的{IDS}；'
                        '左半取卾的咢，右半取卵的卪；仅小字，完整构形不得用描述式〈咢卪〉代替。'),
        'units_per_em': 1024, 'font': 'guji-plane0.ttf',
        'generator': 'tools/dataset/guji_e_zhi_components.py',
        'scan_source': str(SCAN.relative_to(ROOT)),
        'descriptive_ids': IDS,
        'unicode_status': 'independent-codepoint-not-confirmed',
        'unicode_note': IDS_NOTE,
        'donor_glyph_sha256': dict(hashes),
        'external_donors': [],
        'components': parts,
        'approved_glyph': {
            'number_of_contours': glyph.numberOfContours,
            'coordinates': [list(p) for p in glyph.coordinates],
            'end_points': list(glyph.endPtsOfContours), 'flags': list(glyph.flags),
            'instructions': list(glyph.program.getBytecode()),
            'compiled_sha256': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(),
        },
        'metrics': {'hmtx': [1024, glyph.xMin], 'vmtx': [1024, 22]},
        'verification': {
            'max_chamfer': GATE, **dist,
            'taken': {'left_half_of_卾': facts['left']['left'], 'right_half_of_卵': facts['right']['right']},
            'layout': layout,
            'reference': facts,
            'note': ('One contour in the glyph for every contour taken, with as many points as the donor has. The left half of 卾 where it is; '
                     'the right half of 卵 at its own size on the place of the right half of 卾; one scale for the whole. '
                     'The scan score is a regression tripwire, not a target (see chamfer-calibration.json).'),
        },
        'note': ('The six contours of the 咢 of 卾 and the two contours of the right half of 卵. Which contours those are is derived from '
                 'the donors and asserted.'),
    }


# --- views -------------------------------------------------------------------------------------------------

def production_bytes(glyph):
    """The font as it is in production when it already holds this glyph, else a scratch copy."""
    with TTFont(FONT0, recalcTimestamp=False) as font:
        name = font.getBestCmap().get(CP)
        if name is not None and font['glyf'][name].compile(font['glyf']) == glyph.compile(font['glyf']):
            return FONT0.read_bytes()
    return scratch_with([(CP, glyph)])


def glyph_of(font0, items):
    pen = TTGlyphPen(None)
    for rec in items:
        rec.replay(pen)
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    return glyph


def render_query(font_bytes):
    image = Image.new('L', (440, 440), 255)
    ImageDraw.Draw(image).text((44, 44), chr(CP), font=ImageFont.truetype(BytesIO(font_bytes), 220), fill=0)
    return image


def preview(font0, glyph, parts, facts, layout):
    FIGURES.mkdir(parents=True, exist_ok=True)
    font_bytes = production_bytes(glyph)
    image = Image.new('RGB', (1630, 340), '#f8f6f1')
    draw = ImageDraw.Draw(image)
    labels = ['742 页原刻', '卾（供体原样：右边已带点）', '卵（供体原样）', '咢', '卪、卩、鄂', f'组合 U+{CP:04X}']
    faces = [None, ImageFont.truetype(str(FONT0), 212), ImageFont.truetype(str(FONT0), 212), ImageFont.truetype(str(FONT0), 212),
             ImageFont.truetype(str(FONT0), 150), ImageFont.truetype(BytesIO(font_bytes), 212)]
    chars = [None, E_CHAR, LUAN_CHAR, '咢', '卪卩鄂', chr(CP)]
    for i, caption in enumerate(labels):
        x = 136 + i * 272
        label(draw, (x, 28), caption, 18)
        if i == 0:
            scan = Image.open(SCAN).convert('RGB')
            scan = scan.resize((round(scan.width * 242 / scan.height), 242))
            image.paste(scan, (x - scan.width // 2, 70))
        else:
            draw.text((x, 185), chars[i], font=faces[i], fill='#222', anchor='mm')
    image.save(FIGURES / 'result-comparison-e71f.png')
    small = Image.new('RGB', (1070, 330), '#f8f6f1')
    d = ImageDraw.Draw(small)
    label(d, (25, 18), f'U+{CP:04X}：16 / 24 / 32 / 48 px，横排与竖排', 22, anchor='lm')
    text = '作' + chr(CP) + '。'
    for i, size in enumerate([16, 24, 32, 48]):
        f = ImageFont.truetype(BytesIO(font_bytes), size)
        x = 25 + i * 255
        label(d, (x, 67), f'{size}px', 18, fill='#555', anchor='lm')
        d.text((x, 108), text, font=f, fill='#222')
        for j, c in enumerate(text):                      # the vertical column sits clear of the horizontal sample
            d.text((x + 190, 110 + j * size), c, font=f, fill='#222')
    small.save(FIGURES / 'small-text-context-e71f.png')
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><g transform="matrix(1 0 0 -1 0 870)">'
    svg += ''.join(f'<path d="{p["path"]}" fill="{p["color"]}"/>' for p in parts)
    (FIGURES / 'components-e71f.svg').write_text(svg + '</g></svg>\n')
    contour_figure(font0, parts, layout)


def contour_figure(font0, parts, layout):
    """卾 and 卵 with every contour numbered, and the glyph with its contours in the colours of its parts."""
    image = Image.new('RGB', (1740, 520), 'white')
    d = ImageDraw.Draw(image)
    S = 0.38
    panels = [(f'卾 U+{E_CP}：7 条轮廓', contours(font0, E_CHAR), True), (f'卵 U+{LUAN_CP}：4 条轮廓', contours(font0, LUAN_CHAR), True), None]
    result = []
    for i, p in enumerate(parts):
        for k, tf in zip(p['contours'], p['transforms']):
            result.append(moved(contours(font0, p['source_char'])[k], Transform(*tf)))
    panels[2] = (f'U+{CP:04X}：左半六条、右半两条', result, False)
    for i, (title, rs, numbered) in enumerate(panels):
        x0, base = i * 580 + 50, 60 + 880 * S
        to_px = lambda pt: (x0 + pt[0] * S, base - pt[1] * S)
        label(d, (i * 580 + 290, 28), title, 18)
        for k, rec in enumerate(rs):
            _outline(d, rec, parts[([0] * 6 + [1, 2])[k]]['color'] if not numbered else COLORS[k % len(COLORS)], to_px, 3 if not numbered else 2)
            if numbered:
                bx = bbox(rec)
                cx, cy = x0 + (bx[0] + bx[2]) / 2 * S, base - (bx[1] + bx[3]) / 2 * S
                d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill='white', outline='black')
                label(d, (cx, cy), str(k), 15, fill='black')
    label(d, (20, 480), f"卾 取第 1–6 条（咢）留在原位；卵 取第 1 条（卩带钩）与第 2 条（里面的短斜竖），原尺寸放到卾右半原来的位置上；整字再等比 ×{layout['common'][0]}。",
          15, fill='#444', anchor='lm')
    image.save(FIGURES / 'contours-e71f.png')


def calibrate(font0, glyph, parts):
    """Record the scan metric's limits without changing production fonts: the composition against
    the woodblock, each half alone (the reserved slots E702 and E703 hold them in a scratch copy),
    the two donors and the near forms."""
    from guji_pua_patch import chamfer, norm_ink
    def part_glyph(indexes):
        pen = TTGlyphPen(None)
        for i in indexes:
            for k, tf in zip(parts[i]['contours'], parts[i]['transforms']):
                moved(contours(font0, parts[i]['source_char'])[k], Transform(*tf)).replay(pen)
        g = pen.glyph()
        g.recalcBounds(font0['glyf'])
        return g
    units = {0xE702: part_glyph([0]), 0xE703: part_glyph([1, 2])}
    face = ImageFont.truetype(BytesIO(scratch_with([(CP, glyph), (0xE702, units[0xE702]), (0xE703, units[0xE703])])), 220)
    mask = norm_ink(np.asarray(Image.open(MASK).convert('L')) < 128)
    rows = [('composition', chr(CP), face), ('left-half-only', chr(0xE702), face), ('right-half-only', chr(0xE703), face),
            (f'{E_CHAR}-the-donor', E_CHAR, ImageFont.truetype(str(FONT0), 220)), (f'{LUAN_CHAR}-the-donor', LUAN_CHAR, ImageFont.truetype(str(FONT0), 220))]
    rows += [(f'{ch}-near', ch, ImageFont.truetype(str(FONT0), 220)) for ch, _ in NEAR]
    scores = {}
    for lbl, ch, f in rows:
        image = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(image).text((44, 44), ch, font=f, fill=0)
        scores[lbl] = round(float(chamfer(norm_ink(np.asarray(image) < 128), mask)), 3)
    output = EVIDENCE / 'chamfer-calibration.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'method': 'norm_ink128 and PIL220 at (44,44), matching the patcher; scratch copies in memory only',
        'gate': GATE, 'scores': scores, 'decision': DECISION,
    }, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'scores': scores}, ensure_ascii=False))


DECISION = (
    'The scan score is a regression tripwire here, not a target: the glyph follows the small font, not the woodblock '
    '(user rule, 2026-11-26). The glyph is the 咢 of 卾 with the right half of 卵 as the user specified. The headword 卾 '
    'of plane0 is itself printed with a dotted 卩 on the right: the nearest form, recorded here as a control, not the same '
    'glyph (its dot is small, low and joined to the outline; the right half here is wider and carries a slanting stroke inside). '
    'The gate rejects a missing half (left alone and right alone are recorded as controls).'
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write-recipe', action='store_true')
    parser.add_argument('--query', help='write the rough composition to this directory as the sweep query')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--calibrate', action='store_true')
    args = parser.parse_args()
    with TTFont(FONT0, recalcTimestamp=False) as font0:
        hashes = verify_donors(font0)
        if not args.write_recipe and RECIPE.exists():
            verify_donors(font0, frozen_hashes(json.loads(RECIPE.read_text(encoding='utf-8'))))
        glyph, parts, facts, layout, dist = build(font0)
        if args.write_recipe:
            RECIPE.write_text(json.dumps(make_recipe(font0, hashes), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        elif RECIPE.exists():
            if json.loads(RECIPE.read_text(encoding='utf-8')) != make_recipe(font0, hashes):
                raise SystemExit(f'Rebuilt recipe differs from frozen data: {RECIPE.name}')
        else:
            print(f'No frozen recipe at {RECIPE.name} yet; this is the rough composition')
        print(json.dumps({'cp': f'U+{CP:04X}', 'digest': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(),
                          'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                          'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax], 'dist': dist, 'layout': layout}, ensure_ascii=False))
        if args.query:
            out = Path(args.query)
            out.mkdir(parents=True, exist_ok=True)
            path = out / 'rough-e71f.png'
            render_query(scratch_with([(CP, glyph)])).save(path)
            print('wrote', path)
        if args.preview:
            preview(font0, glyph, parts, facts, layout)
        if args.calibrate:
            calibrate(font0, glyph, parts)


if __name__ == '__main__':
    main()
