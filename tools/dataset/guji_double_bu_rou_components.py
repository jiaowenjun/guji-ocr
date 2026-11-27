#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rebuild U+E71D ⿱⿱⺊禸⿱⺊禸 from complete small-font components.

The form the woodblock of @734 prints under 作 in the 𠨁 entry (「【字林】與禼同。蟲名。又人名.
又作X〈㔽下木〉。」). The station and ctext print it as the description 〈𠧚下禸〉; the user
rejected that: it is two ⿱⺊禸, one above the other, the upper one smaller. No IDS in the
local CHISE snapshot is ⿱⿱⺊禸⿱⺊禸; 𠨁 U+20A01 and 𥜽 U+2573D (⿳⺊冈禸) are other forms.

The reference is 𥜽 (the user's choice). The unit ⿱⺊禸 is built the way 𥜽 keeps its ⺊ on
a frame: the contour of 𥜽 that holds the glyph's highest point is the ⺊ joined to an open
冂, and it is taken whole, with a 厶 inside. The 厶 is the standalone 厶 U+53B6 (plane0), sized
and placed as the 厶 of 𥜽's own 禸 sits in its frame: filling the frame across, its base level
with the feet of the walls, its top in the top line. 𥜽's own 厶 cannot be taken: it is one
contour with the frame of its 禸.

Which contours are taken is derived and asserted: in 𥜽 the contour holding the highest point
is the frame under the ⺊, the one holding the lowest point is the 禸; 厶 is one contour. A
glyph is refused when it does not end up with one contour per contour taken, with as many
points in each.

The glyph follows the small font, not the woodblock (user rule, 2026-11-26). The two units have
one shape: pressed down a little so that both fit where 𥜽 stands, the lower one a little
wider than in 𥜽 so that the glyph is about as wide as its neighbours, the upper one
UPPER_OVER_LOWER of it. They share the axis of their ⺊. The whole is scaled to put the top on 848.

Revision 2 (the user's choice, 2026-11-27: 「将厶缩小」) changes the 厶 only: SI_SHRINK of the width
and the height it has at revision 1, in both units, its base level with the feet of the walls as
before, so that it keeps clear of the walls and of the top line. The frames, the ⺊ and the
outline of the whole glyph are where revision 1 put them. Revision 1 is still built by
--revision 1 and its frozen recipe still reproduces (the facts of a later revision are not
written into it).

Default checks the frozen recipe of the current revision without writing a font. --write-recipe
writes the authoring JSON; production insertion uses guji_pua_patch.py. --query DIR renders the
rough composition for the same-form search. --preview draws the figures. --calibrate records
scan-distance controls. None of these writes a font.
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
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

from guji_bu_jiong_wen_components import label_font
from guji_bu_ri_stack_components import _outline, contour_counts, scratch_with, take
from guji_ge_bi_components import _distance, _sample
from guji_songti_components import bbox, contours, moved

ROOT = Path(__file__).resolve().parents[2]
FONT0 = ROOT / 'guji-preview-grid/public/fonts/guji-plane0.ttf'
FONT2 = ROOT / 'guji-preview-grid/public/fonts/guji-plane2.ttf'
EVIDENCE = ROOT / 'docs/research/evidence/e71d'
FIGURES = ROOT / 'docs/research/figures/e71d'
SCAN = ROOT / 'tools/dataset/font-sources/e71d-scan-original.png'
MASK = ROOT / 'tools/dataset/font-sources/e71d-scan-mask.png'
CP = 0xE71D
IDS = '⿱⿱⺊禸⿱⺊禸'
VERSION = 1           # the revision the slot was inserted with
REVISION = 2          # the current revision: the 厶 smaller (the user's choice, 2026-11-27)
REF_CHAR, REF_CP, REF_IDS, REF_FONT = '𥜽', '2573D', '⿳⺊冈禸', 'guji-plane2.ttf'
SI_CHAR, SI_CP, SI_FONT = '厶', '53B6', 'guji-plane0.ttf'
HEADWORD, HEADWORD_CP = '𠨁', '20A01'
AXIS = 512.0          # the ink of the glyph is centred on this in the em
TOP = 848.0           # the anchor's top: an inserted glyph inherits the anchor's vmtx [1024, 22]
LOWER_ACROSS = 1.12   # the lower unit across: a little wider than in 𥜽, so that the glyph is about as wide as its neighbours
UPPER_OVER_LOWER = 0.80   # the upper unit is the lower one at this share (the woodblock keeps them nearly alike; the user: 上小下大)
GAP = 30.0            # between the feet of the upper unit's frame and the top of the lower ⺊
MIN_UNIT_GAP = 20.0
SI_FILL = 0.98        # at revision 1 the 厶 spans this share of the frame's width (𥜽's own: 0.997; a little is kept clear of the walls)
SI_SHRINK = 0.80      # from revision 2 on: the 厶 at this share of the width and the height it has at revision 1, in both units
MIN_SI_CLEAR = 24.0   # from revision 2 on: the 厶 keeps at least this distance from its frame, across and under the top line
GATE = 4.5
COLORS = ['#2563a6', '#d43a2f', '#258054', '#e08a00', '#7a3fb5', '#0f9c9c']
IDS_NOTE = (
    '本地 CHISE 快照里没有 IDS 为 ⿱⿱⺊禸⿱⺊禸 的编码字，也没有任何含 ⺊禸 的 IDS。字头 𠨁 U+20A01 的 IDS 是 ⿳⺊𠔿⿵冂𧘇，'
    '𥜽 U+2573D 是 ⿳⺊冈禸：两者在 plane2 里的字形都是⺊上、冈中、禸下，冈的框里是交叉的㐅；目标的上半是小禸（框里是厶）、'
    '禸上还有一个⺊，与之不同。站方与 ctext 把它写成描述式〈𠧚下禸〉；用户判定：「站方将该字写作〈𠧚下禸〉，不采用」，'
    '并说明「该字上下同构（都是⿱⺊禸），但上小下大」。'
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


def verify_donors(font0, font2, frozen=None):
    """The donor hashes as they are in the fonts ({'internal': …, 'external': …}), after the
    rebuild check of every glyph the recipe depends on."""
    if font0['head'].unitsPerEm != 1024 or font2['head'].unitsPerEm != 1024:
        raise ValueError('Expected 1024-unit Songti fonts')
    hashes = {'internal': {SI_CP: compiled_sha(font0, SI_CHAR)},
              'external': {REF_CP: compiled_sha(font2, REF_CHAR)}}
    rebuilds(font2, REF_CHAR)
    rebuilds(font0, SI_CHAR)
    if frozen is not None and hashes != frozen:
        raise ValueError('A donor changed since the recipe was frozen; review the source contours')
    return hashes


def frozen_hashes(recipe):
    return {'internal': recipe['donor_glyph_sha256'], 'external': recipe['external_donors'][0]['glyph_sha256']}


def recipe_path(revision):
    """The frozen recipe of a revision (the first one was committed as e71d-songti-v1.json)."""
    return ROOT / f'tools/dataset/font-sources/e71d-songti-v{revision}.json'


# --- measuring on the reference ------------------------------------------------------------------------------

def hcross(rec, yy):
    """Where an outline crosses a height: (x, ascending)."""
    _points, edges = _sample(rec)
    xs = []
    for s, e in edges:
        if (s[1] - yy) * (e[1] - yy) <= 0 and s[1] != e[1]:
            xs.append(s[0] + (yy - s[1]) / (e[1] - s[1]) * (e[0] - s[0]))
    return sorted(xs)


def vcross(rec, xx):
    """Where an outline crosses a vertical line: (y, ascending)."""
    _points, edges = _sample(rec)
    ys = []
    for s, e in edges:
        if (s[0] - xx) * (e[0] - xx) <= 0 and s[0] != e[0]:
            ys.append(s[1] + (xx - s[0]) / (e[0] - s[0]) * (e[1] - s[1]))
    return sorted(ys)


def frame(rec):
    """An open 冂 seen on one contour: the inner edges of its walls, the feet of the walls
    (the lowest point of the contour) and the y of its top line."""
    b = bbox(rec)
    xs = hcross(rec, (b[1] + b[3]) / 2)
    if len(xs) < 4 or len(xs) % 2:
        raise ValueError(f'Not a frame of two walls: crossings {xs}')
    left, right = xs[1], xs[-2]      # the inner edges of the walls: nothing lies outside them, whatever hangs inside
    ys = vcross(rec, left + 0.2 * (right - left))
    if len(ys) < 2:
        raise ValueError(f'No top line found at x={left + 0.2 * (right - left):.0f}')
    return {'left_inner': left, 'right_inner': right, 'feet': b[1], 'line_bottom': ys[-2], 'line_top': ys[-1]}


# --- which contours ------------------------------------------------------------------------------------------

def pieces(font0, font2):
    """(unit frame of 𥜽, 厶, facts). In 𥜽 the contour holding the highest point is the ⺊
    joined to the frame under it; the one holding the lowest point is the 禸; the third is the
    㐅 of 冈. 厶 is one contour."""
    recs = contours(font2, REF_CHAR)
    boxes = [bbox(r) for r in recs]
    high = [i for i, b in enumerate(boxes) if b[3] == max(x[3] for x in boxes)]
    low = [i for i, b in enumerate(boxes) if b[1] == min(x[1] for x in boxes)]
    if len(recs) != 3 or len(high) != 1 or len(low) != 1 or high[0] == low[0]:
        raise ValueError(f'𥜽 does not have the three parts expected: {len(recs)} contours')
    unit, rou = recs[high[0]], recs[low[0]]
    fu, fr = frame(unit), frame(rou)
    if not (fu['feet'] > fr['line_top'] and fu['line_top'] < boxes[high[0]][3] - 150):
        raise ValueError('The upper part of 𥜽 is not a frame under a ⺊ above the 禸')
    si = contours(font0, SI_CHAR)
    if len(si) != 1:
        raise ValueError(f'厶 is {len(si)} contours, not one')
    # How the 厶 of 𥜽 fills the frame of its 禸: across the whole width, down to the feet.
    points, _edges = _sample(rou)
    inner = points[(points[:, 0] > fr['left_inner'] + 1) & (points[:, 0] < fr['right_inner'] - 1)]
    fill = {'across': round(float(inner[:, 0].max() - inner[:, 0].min()) / (fr['right_inner'] - fr['left_inner']), 4),
            'feet_to_base': round(float(inner[:, 1].min() - fr['feet']), 2),
            'top_above_line': round(float(inner[:, 1].max() - fr['line_top']), 2)}
    rest = [i for i in range(3) if i not in (high[0], low[0])]
    facts = {
        'reference': {'char': REF_CHAR, 'cp': f'U+{REF_CP}', 'ids': REF_IDS, 'font': REF_FONT, 'contours': len(recs),
                      'boxes': [[round(v, 1) for v in b] for b in boxes], 'points': contour_counts(recs, [0, 1, 2], Transform()),
                      'unit_frame_contour': high[0], 'rou_contour': low[0], 'wu_contour': rest[0],
                      'unit_frame': {k: round(v, 2) for k, v in fu.items()}, 'rou_frame': {k: round(v, 2) for k, v in fr.items()},
                      'how_the_si_fills_the_rou': fill},
        'si': {'char': SI_CHAR, 'cp': f'U+{SI_CP}', 'font': SI_FONT, 'contours': 1, 'box': [round(v, 1) for v in bbox(si[0])],
               'points': contour_counts(si, [0], Transform())},
    }
    return unit, si[0], facts


# --- layout ---------------------------------------------------------------------------------------------------

def placement(unit, si, facts, revision=REVISION):
    """([(contour, affine)] × 4, facts): native donor coordinates into the glyph's. The unit
    frame of 𥜽 and a 厶 inside it form one ⿱⺊禸. Both units have one shape: the lower one
    LOWER_ACROSS as wide as in 𥜽, both pressed down as far as it takes for the lower unit, the
    upper one (UPPER_OVER_LOWER of it) and GAP to fit between the top and the base of 𥜽.
    They share the axis of their ⺊. At revision 1 the 厶 fills its frame the way the 厶 of 𥜽
    fills the frame of its 禸; from revision 2 on it is SI_SHRINK of that, its base kept level
    with the feet of the walls."""
    ref = facts['reference']
    f = ref['unit_frame']
    ub, sb = bbox(unit), bbox(si)
    vertical = hcross(unit, ub[3] - 100)
    if len(vertical) < 2 or vertical[0] > vertical[1]:
        raise ValueError('No ⺊ vertical found at the top of the unit')
    bu_axis = (vertical[0] + vertical[1]) / 2
    height = ub[3] - ub[1]
    base, top = ref['boxes'][ref['rou_contour']][1], ub[3]
    across = LOWER_ACROSS
    down = (top - base - GAP) / (height * across * (1 + UPPER_OVER_LOWER))
    if not 0.6 < down <= 1.0:
        raise ValueError(f'The units would have to be pressed down to {down:.3f} of their height')
    lower, upper = (across, across * down), (across * UPPER_OVER_LOWER, across * down * UPPER_OVER_LOWER)
    shrink = SI_SHRINK if revision >= 2 else 1.0      # only from the second revision on, so that the first revision's recipe still reproduces
    si_w = SI_FILL * (f['right_inner'] - f['left_inner']) * shrink
    si_top = (f['line_top'] + f['line_bottom']) / 2
    si_h = (si_top - f['feet']) * shrink
    kx, ky = si_w / (sb[2] - sb[0]), si_h / (sb[3] - sb[1])
    si_axis = (f['left_inner'] + f['right_inner']) / 2

    def one(scale, bottom):                 # scale = (across, down): one shape for both units
        sx, sy = scale
        t_unit = Transform(sx, 0, 0, sy, -sx * bu_axis, bottom - sy * ub[1])
        if revision >= 2:                   # the smaller 厶 stands on the feet of the walls
            y = bottom + sy * (f['feet'] - ub[1]) - ky * sy * sb[1]
        else:                               # revision 1: its top in the top line
            y = bottom + sy * (si_top - ub[1]) - ky * sy * sb[3]
        t_si = Transform(kx * sx, 0, 0, ky * sy, sx * (si_axis - bu_axis) - kx * sx * (sb[0] + sb[2]) / 2, y)
        return [(unit, t_unit), (si, t_si)]

    placed = one(lower, base) + one(upper, base + lower[1] * height + GAP)
    xs = [v for rec, tf in placed for v in (bbox(moved(rec, tf))[0], bbox(moved(rec, tf))[2])]
    shift = AXIS - (min(xs) + max(xs)) / 2
    placed = [(rec, Transform(1, 0, 0, 1, shift, 0).transform(tf)) for rec, tf in placed]
    scale = TOP / top
    placed = [(rec, Transform(scale, 0, 0, scale, AXIS * (1 - scale), TOP - scale * top).transform(tf)) for rec, tf in placed]
    boxes = [bbox(moved(rec, tf)) for rec, tf in placed]
    layout = {'unit': 'the ⺊ with the frame under it, as one contour of 𥜽, and a 厶 inside',
              'lower_scale': [round(v, 4) for v in lower], 'upper_scale': [round(v, 4) for v in upper],
              'upper_over_lower': UPPER_OVER_LOWER, 'pressed_down_to': round(down, 4),
              'gap_native_units': GAP, 'reference_top_and_base': [round(top, 1), round(base, 1)],
              'si_scale_in_the_unit': [round(kx, 4), round(ky, 4)], 'si_fill_across': SI_FILL,
              'part_boxes': [[round(v, 2) for v in b] for b in boxes],
              'glyph_width': round(max(b[2] for b in boxes) - min(b[0] for b in boxes), 2), 'common': [round(scale, 4)]}
    if revision >= 2:                       # only from the second revision on, so that the first revision's recipe still reproduces
        layout['si_fill_across'] = round(SI_FILL * shrink, 4)
        layout.update({'si_shrink': shrink, 'si_base': 'level with the feet of the walls (at revision 1 the top was in the top line)'})
    return placed, layout


def build(font0, font2, revision=REVISION):
    """The glyph, its parts as recipe components, the inventory facts, the layout facts, and
    the smallest distance between the two units."""
    verify_donors(font0, font2)
    unit, si, facts = pieces(font0, font2)
    placed, layout = placement(unit, si, facts, revision)
    uc = facts['reference']['unit_frame_contour']
    plan = [
        (REF_CHAR, REF_FONT, [uc], placed[0], '下部（⺊连着框：𥜽的上半那条轮廓，略放大）', COLORS[0]),
        (SI_CHAR, SI_FONT, [0], placed[1], '下部的厶（独体厶，按𥜽禸里厶的填法放进框里）', COLORS[1]),
        (REF_CHAR, REF_FONT, [uc], placed[2], '上部（同一条轮廓，缩小）', COLORS[2]),
        (SI_CHAR, SI_FONT, [0], placed[3], '上部的厶（同上，缩小）', COLORS[3]),
    ]
    donor_font = {REF_FONT: font2, SI_FONT: font0}
    parts, pen = [], TTGlyphPen(None)
    for char, font_name, indices, (rec, transform), role, color in plan:
        if transform.xx * transform.yy - transform.xy * transform.yx <= 0:
            raise ValueError('Reflected source component')
        recs = contours(donor_font[font_name], char)
        if bbox(recs[indices[0]]) != bbox(rec):
            raise ValueError(f'{char}: the contour placed is not contour {indices} of the donor')
        source = take(recs, indices)
        result = moved(source, transform)
        result.replay(pen)
        src, dst = SVGPathPen(None), SVGPathPen(None)
        source.replay(src)
        result.replay(dst)
        parts.append({'source_char': char, 'codepoint': f'U+{ord(char):X}', 'source_font': font_name,
                      'contours': list(indices), 'role': role, 'color': color,
                      'source_bounds': list(bbox(source)), 'bounds': list(bbox(result)), 'transform': list(transform),
                      'extraction': 'complete contours; one positive affine per component; no trimming, mirroring, redrawing or union',
                      'source_path': src.getCommands(), 'path': dst.getCommands()})
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    taken = [i for p in parts for i in p['contours']]
    ends = list(glyph.endPtsOfContours)
    counts = [ends[0] + 1] + [ends[i] - ends[i - 1] for i in range(1, len(ends))]
    alone = [n for p in parts for n in contour_counts(contours(donor_font[p['source_font']], p['source_char']), p['contours'], Transform(*p['transform']))]
    if glyph.numberOfContours != len(taken) or counts != alone:
        raise ValueError(f'{len(taken)} contours were taken and the glyph has {glyph.numberOfContours}; points per contour {counts} against {alone}')
    if abs(glyph.yMax - TOP) > 0.5 or glyph.xMin < 0 or glyph.xMax > 1024:
        raise ValueError('yMax must stay 848 to inherit the anchor vertical origin; the glyph must sit in the em')
    low_ink = [moved(take(contours(donor_font[p['source_font']], p['source_char']), p['contours']), Transform(*p['transform'])) for p in parts[:2]]
    up_ink = [moved(take(contours(donor_font[p['source_font']], p['source_char']), p['contours']), Transform(*p['transform'])) for p in parts[2:]]
    gap = min(_distance(a, b) for a in low_ink for b in up_ink)
    if gap < MIN_UNIT_GAP:
        raise ValueError(f'The two units touch or overlap: {gap:.2f}')
    if revision >= 2:       # the smaller 厶 keeps clear of its frame: the point of the revision
        clear = [_distance(frame_, si_) for frame_, si_ in ((low_ink[0], low_ink[1]), (up_ink[0], up_ink[1]))]
        if min(clear) < MIN_SI_CLEAR:
            raise ValueError(f'The 厶 is too close to its frame: {[round(c, 2) for c in clear]}')
        layout['si_clearance_units'] = [round(c, 2) for c in clear]
    return glyph, parts, facts, layout, round(gap, 2)


def make_recipe(font0, font2, hashes, revision=REVISION):
    glyph, parts, facts, layout, gap = build(font0, font2, revision)
    recipe = {
        'schema': 2, 'scheme': 'compose',
        'construction': 'two-bu-rou-units-from-the-frame-of-u2573d-and-the-si-of-u53b6',
        'revision': revision,
        'description': (f'U+{CP:04X}：康熙 @734 𠨁条「【字林】與禼同。蟲名。又人名。又作X〈㔽下木〉。」里的{IDS}，'
                        '两个⿱⺊禸上下相叠、上小下大；仅小字，完整构形不得用描述式〈𠧚下禸〉或 𠨁、𥜽 代替。'),
        'units_per_em': 1024, 'font': 'guji-plane0.ttf',
        'generator': 'tools/dataset/guji_double_bu_rou_components.py',
        'scan_source': str(SCAN.relative_to(ROOT)),
        'descriptive_ids': IDS,
        'unicode_status': 'independent-codepoint-not-confirmed',
        'unicode_note': IDS_NOTE,
        'donor_glyph_sha256': dict(hashes['internal']),
        'external_donors': [{
            'font': 'guji-preview-grid/public/fonts/guji-plane2.ttf',
            'font_sha256': hashlib.sha256(FONT2.read_bytes()).hexdigest(),
            'glyph_sha256': dict(hashes['external']),
        }],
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
            'max_chamfer': GATE, 'measured_min_unit_distance_units': gap, 'min_unit_gap_units': MIN_UNIT_GAP,
            'taken': {f'frame_with_⺊_of_{REF_CHAR}_twice': [facts['reference']['unit_frame_contour']] * 2, 'si_whole_twice': [0, 0]},
            'layout': layout,
            'reference': facts['reference'], 'si': facts['si'],
            'note': ('One contour in the glyph for every contour taken, with as many points as the donor has. '
                     f"Both units are the frame with its ⺊ from 𥜽, pressed down to {layout['pressed_down_to']} of its height: the lower one {layout['lower_scale'][0]} as wide, "
                     f"the upper one {layout['upper_over_lower']} of it. The whole is scaled to put the top on 848. "
                     'The scan score is a regression tripwire, not a target (see chamfer-calibration.json).'),
        },
        'note': ('Two complete components twice over: the contour of 𥜽 that holds the ⺊ joined to the frame under it, and the whole '
                 f'厶 {SI_CHAR} U+{SI_CP}. Which contours those are is derived from the donors and asserted.'),
    }
    if revision >= 2:   # only from the second revision on, so that the first revision's recipe still reproduces
        recipe['revises'] = {
            'revision': 1, 'recipe': str(recipe_path(1).relative_to(ROOT)),
            'compiled_sha256': hashlib.sha256(build(font0, font2, 1)[0].compile(font0['glyf'])).hexdigest(),
            'what_changed': (f'the 厶 only: {SI_SHRINK} of the width and the height it has at revision 1, its base kept level with the '
                             'feet of the walls; the frames, the ⺊ and the outline of the whole glyph are unchanged'),
        }
        recipe['verification']['note'] += (f" Revision {revision}: the 厶 at {SI_SHRINK} of its revision 1 size in both units, its base level "
                                           f"with the feet of the walls; it keeps {layout['si_clearance_units']} units from its frame "
                                           f"(at least {MIN_SI_CLEAR}).")
    return recipe


# --- views -------------------------------------------------------------------------------------------------

def production_bytes(glyph):
    """The font as it is in production when it already holds this glyph, else a scratch copy."""
    with TTFont(FONT0, recalcTimestamp=False) as font:
        name = font.getBestCmap().get(CP)
        if name is not None and font['glyf'][name].compile(font['glyf']) == glyph.compile(font['glyf']):
            return FONT0.read_bytes()
    return scratch_with([(CP, glyph)])


def render_query(font_bytes):
    image = Image.new('L', (440, 440), 255)
    ImageDraw.Draw(image).text((44, 44), chr(CP), font=ImageFont.truetype(BytesIO(font_bytes), 220), fill=0)
    return image


def suffix(revision):
    """'' for the first revision (its files are committed without one), '-v2' from the second on."""
    return '' if revision == 1 else f'-v{revision}'


def contour_figure(font0, font2, glyph, parts, facts, layout, revision=REVISION):
    """The reference with every contour numbered, 厶, and the glyph with its contours in the colours of its parts."""
    image = Image.new('RGB', (1710, 500), 'white')
    d = ImageDraw.Draw(image)
    S = 0.36
    ref = facts['reference']
    result = [moved(take(contours(font2 if p['source_font'] == REF_FONT else font0, p['source_char']), p['contours']), Transform(*p['transform'])) for p in parts]
    panels = [
        (f'𥜽 U+{REF_CP}：{ref["contours"]} 条轮廓', contours(font2, REF_CHAR), True),
        (f'厶 U+{SI_CP}：1 条轮廓', contours(font0, SI_CHAR), True),
        (f'U+{CP:04X}：⺊框两条、厶两条', result, False),
    ]
    for i, (title, recs, numbered) in enumerate(panels):
        x0, base = i * 570 + 40, 60 + 870 * S
        to_px = lambda p: (x0 + p[0] * S, base - p[1] * S)
        d.text((i * 570 + 285, 28), title, font=label_font(18), fill='#222', anchor='mm')
        for k, rec in enumerate(recs):
            _outline(d, rec, parts[k]['color'] if not numbered else COLORS[k % len(COLORS)], to_px, 3 if not numbered else 2)
            if numbered:
                bx = bbox(rec)
                cx, cy = x0 + (bx[0] + bx[2]) / 2 * S, base - (bx[1] + bx[3]) / 2 * S
                d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill='white', outline='black')
                d.text((cx, cy), str(k), font=label_font(15), fill='black', anchor='mm')
    si_note = (f"厶整字取两次，按𥜽禸里厶的填法放进框里。" if revision == 1 else
               f"厶整字取两次，缩到第 1 版的 {layout['si_shrink']}（横向占框内宽 {layout['si_fill_across']}），底边仍与墙脚齐平，离框 {layout['si_clearance_units']}。")
    d.text((20, 462), f"𥜽 取第 {ref['unit_frame_contour']} 条（⺊连着框）两次：下部 宽×{layout['lower_scale'][0]:.2f} 高×{layout['lower_scale'][1]:.2f}，上部是下部的 {layout['upper_over_lower']:.2f}；"
                      f"禸（第 {ref['rou_contour']} 条）与㐅（第 {ref['wu_contour']} 条）不取。{si_note}",
           font=label_font(16), fill='#444')
    image.save(FIGURES / f'contours-e71d{suffix(revision)}.png')


def preview(font0, font2, glyph, parts, facts, layout, revision=REVISION):
    FIGURES.mkdir(parents=True, exist_ok=True)
    end = suffix(revision)
    font_bytes = production_bytes(glyph)
    image = Image.new('RGB', (1360, 340), '#f8f6f1')
    draw = ImageDraw.Draw(image)
    labels = ['734 页原刻', '𥜽（取⺊连着框的那条轮廓）', '厶（独体，放进框里）', '参考字形 𥜽', f'组合 U+{CP:04X}' + (f' v{revision}' if revision > 1 else '')]
    faces = [None, ImageFont.truetype(str(FONT2), 212), ImageFont.truetype(str(FONT0), 212), ImageFont.truetype(str(FONT2), 212),
             ImageFont.truetype(BytesIO(font_bytes), 212)]
    chars = [None, REF_CHAR, SI_CHAR, REF_CHAR, chr(CP)]
    for i, label in enumerate(labels):
        x = 136 + i * 272
        draw.text((x, 28), label, font=label_font(19), fill='#222', anchor='mm')
        if i == 0:
            scan = Image.open(SCAN).convert('RGB')
            scan = scan.resize((round(scan.width * 242 / scan.height), 242))
            image.paste(scan, (x - scan.width // 2, 70))
        else:
            draw.text((x, 185), chars[i], font=faces[i], fill='#222', anchor='mm')
    image.save(FIGURES / f'result-comparison-e71d{end}.png')
    small = Image.new('RGB', (1070, 330), '#f8f6f1')
    d = ImageDraw.Draw(small)
    d.text((25, 18), f'U+{CP:04X}：16 / 24 / 32 / 48 px，横排与竖排', font=label_font(22), fill='#222')
    text = '作' + chr(CP) + '。'
    for i, size in enumerate([16, 24, 32, 48]):
        f = ImageFont.truetype(BytesIO(font_bytes), size)
        x = 25 + i * 255
        d.text((x, 67), f'{size}px', font=label_font(18), fill='#555')
        d.text((x, 108), text, font=f, fill='#222')
        for j, c in enumerate(text):                      # the vertical column sits clear of the horizontal sample
            d.text((x + 190, 110 + j * size), c, font=f, fill='#222')
    small.save(FIGURES / f'small-text-context-e71d{end}.png')
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><g transform="matrix(1 0 0 -1 0 870)">'
    svg += ''.join(f'<path d="{p["path"]}" fill="{p["color"]}"/>' for p in parts)
    (FIGURES / f'components-e71d{end}.svg').write_text(svg + '</g></svg>\n')
    contour_figure(font0, font2, glyph, parts, facts, layout, revision)
    if revision > 1:
        revision_figure(font0, font2, glyph, revision)


def revision_figure(font0, font2, glyph, revision):
    """From the second revision on: the first revision above the current one, the same line of
    text at four sizes. The first revision is built by its own rule and holds a free slot of a
    scratch copy (0xE720); nothing is read from a font file."""
    first = build(font0, font2, 1)[0]
    first.recalcBounds(font0['glyf'])
    old = 0xE720
    blob = scratch_with([(CP, glyph), (old, first)])
    image = Image.new('RGB', (1120, 700), '#f8f6f1')
    d = ImageDraw.Draw(image)
    d.text((25, 18), f'U+{CP:04X}：v1 与 v{revision}，16 / 24 / 32 / 48 px（每档上行 v1、下行 v{revision}）；大字并排', font=label_font(22), fill='#222')
    for i, size in enumerate([16, 24, 32, 48]):
        f = ImageFont.truetype(BytesIO(blob), size)
        x = 70 + i * 262
        d.text((x, 60), f'{size}px', font=label_font(18), fill='#555')
        for row, code in ((0, old), (1, CP)):
            y = 92 + row * (size + 10)
            d.text((x, y), '作' + chr(code) + '。', font=f, fill='#222')
    big = ImageFont.truetype(BytesIO(blob), 310)
    for x, code, label in ((370, old, 'v1'), (780, CP, f'v{revision}')):
        d.text((x, 275), label, font=label_font(21), fill='#222', anchor='mm')
        d.text((x, 290), chr(code), font=big, fill='#222')
    image.save(FIGURES / f'revision-v1-v{revision}-e71d.png')


def calibrate(font0, font2, glyph, parts, revision=REVISION):
    """Record the scan metric's limits without changing production fonts: the composition
    against the woodblock, next to each unit alone (the reserved slots E702 and E703 hold
    them in a scratch copy), the reference and the encoded headword; from the second revision
    on also the first revision (a free slot of the scratch copy, 0xE720)."""
    from guji_pua_patch import chamfer, norm_ink
    donor_font = {REF_FONT: font2, SI_FONT: font0}
    units = {}
    for slot, keep in ((0xE702, parts[:2]), (0xE703, parts[2:])):
        pen = TTGlyphPen(None)
        for p in keep:
            moved(take(contours(donor_font[p['source_font']], p['source_char']), p['contours']), Transform(*p['transform'])).replay(pen)
        units[slot] = pen.glyph()
        units[slot].recalcBounds(font0['glyf'])
    extra, rows_extra = [], []
    if revision > 1:
        extra.append((0xE720, build(font0, font2, 1)[0]))
        rows_extra.append(('revision-1-composition', chr(0xE720), 'the glyph as revision 1 has it, against the same scan'))
    face = ImageFont.truetype(BytesIO(scratch_with([(CP, glyph), (0xE702, units[0xE702]), (0xE703, units[0xE703])] + extra)), 220)
    mask = norm_ink(np.asarray(Image.open(MASK).convert('L')) < 128)
    rows = [('composition', chr(CP), face), ('lower-unit-only', chr(0xE702), face), ('upper-unit-only', chr(0xE703), face),
            (f'{REF_CHAR}-the-reference', REF_CHAR, ImageFont.truetype(str(FONT2), 220)),
            (f'{HEADWORD}-the-encoded-headword', HEADWORD, ImageFont.truetype(str(FONT2), 220))]
    rows += [(label, ch, face) for label, ch, _ in rows_extra]
    scores = {}
    for label, ch, f in rows:
        image = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(image).text((44, 44), ch, font=f, fill=0)
        scores[label] = round(float(chamfer(norm_ink(np.asarray(image) < 128), mask)), 3)
    output = EVIDENCE / f'chamfer-calibration{suffix(revision)}.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'method': 'norm_ink128 and PIL220 at (44,44), matching the patcher; scratch copies in memory only',
        'gate': GATE, 'scores': scores, 'decision': DECISION if revision == 1 else DECISION_V2,
    }, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'scores': scores}, ensure_ascii=False))


DECISION = (
    'The scan score is a regression tripwire here, not a target: the glyph follows the small font, '
    'not the woodblock (user rule, 2026-11-26). The woodblock prints a ⺊ on a small 禸 over a ⺊ on a larger 禸 in one cell; '
    'the font keeps the ⺊ with the frame under it as 𥜽 has it, with a 厶 inside each, both units pressed down a little, '
    'the upper one smaller than the lower. The gate rejects a missing unit (lower-only and upper-only are recorded as controls).'
)

DECISION_V2 = (
    'The scan score stays a regression tripwire: the glyph follows the small font, not the woodblock (user rule, 2026-11-26), '
    'and revision 2 is the user\'s own choice, 「将厶缩小」, not a move towards the scan. The 厶 of both units is smaller than at '
    'revision 1 and keeps clear of its frame; the frames, the ⺊ and the outline of the whole glyph are unchanged. The gate '
    'still rejects a missing unit (lower-only and upper-only), and the first revision is recorded beside as a control.'
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write-recipe', action='store_true')
    parser.add_argument('--revision', type=int, choices=(1, REVISION), default=REVISION, help='the revision to build and check (default: the current one)')
    parser.add_argument('--query', help='write the rough composition to this directory as the sweep query')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--calibrate', action='store_true')
    args = parser.parse_args()
    revision = args.revision
    recipe = recipe_path(revision)
    with TTFont(FONT0, recalcTimestamp=False) as font0, TTFont(FONT2, recalcTimestamp=False) as font2:
        hashes = verify_donors(font0, font2)
        if not args.write_recipe and recipe.exists():
            verify_donors(font0, font2, frozen_hashes(json.loads(recipe.read_text(encoding='utf-8'))))
        glyph, parts, facts, layout, gap = build(font0, font2, revision)
        if args.write_recipe:
            recipe.write_text(json.dumps(make_recipe(font0, font2, hashes, revision), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        elif recipe.exists():
            if json.loads(recipe.read_text(encoding='utf-8')) != make_recipe(font0, font2, hashes, revision):
                raise SystemExit(f'Rebuilt recipe differs from frozen data: {recipe.name}')
        else:
            print(f'No frozen recipe at {recipe.name} yet; this is the rough composition')
        print(json.dumps({'cp': f'U+{CP:04X}', 'revision': revision, 'digest': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(),
                          'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                          'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax], 'gap': gap,
                          'layout': layout, 'reference': facts['reference']}, ensure_ascii=False))
        if args.query:
            out = Path(args.query)
            out.mkdir(parents=True, exist_ok=True)
            path = out / f'rough-e71d{suffix(revision)}.png'
            render_query(scratch_with([(CP, glyph)])).save(path)
            print('wrote', path)
        if args.preview:
            preview(font0, font2, glyph, parts, facts, layout, revision)
        if args.calibrate:
            calibrate(font0, font2, glyph, parts, revision)


if __name__ == '__main__':
    main()
