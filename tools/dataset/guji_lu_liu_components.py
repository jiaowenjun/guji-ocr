#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rebuild U+E71C ⿱卤𫶧 from complete small-font components.

The form the woodblock of @734 prints under 作 in the 𠧼 entry (「【字彙補】古文粟字。註詳
米部六畫。亦作X𥹟。」). The station and ctext print it as the description 〈卤下巛〉; the user
rejected that: below 卤 the woodblock has the three strokes of 𫶧 (丿, 丨, and one that runs
into a long 乚), not 巛. The top is the 卤 of 𠨄 (⿱卤冋, plane2), the bottom the 𫶧 of 㐬
(⿱亠𠫝, plane0). No IDS in the local CHISE snapshot is ⿱卤𫶧.

Which contours are taken is derived from each donor and asserted, never typed as an
index. A donor of two stacked halves is split at the widest vertical gap between the bottom
edges of its contours. The upper half of 𠨄 must then be the frame that holds the glyph's
highest point together with every contour lying inside that frame's box; the lower half of
㐬 must be three strokes, the middle one by x the narrow vertical. A glyph is refused when
it does not end up with one contour per contour taken, with as many points in each.

The glyph follows the small font, not the woodblock (user rule, 2026-11-26). Where the 𫶧
stands under the 卤 is the font's own relation between a box and the 𫶧 under it, measured
here on 𤽇 (⿱白𫶧, plane2): the middle stroke's top as far under the box's bottom edge, as
far left of the box's centre, and the whole standing on the base 𤽇 keeps. The 卤 stays
where 𠨄 keeps it, at its own size. The 𫶧 keeps its width and stroke weights; its height
is reduced to reach that base, the way this font gives 𫶧 a different height in each of
its hosts. The whole is scaled to put the top on 848.

Default checks the frozen recipe without writing a font. --write-recipe writes the authoring
JSON; production insertion uses guji_pua_patch.py. --query DIR renders the rough composition
for the same-form search. --preview draws the figures. --calibrate records scan-distance
controls. None of these writes a font.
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
from guji_bu_ri_stack_components import _alone, _outline, contour_counts, scratch_with, take
from guji_ge_bi_components import _distance
from guji_songti_components import bbox, contours, moved

ROOT = Path(__file__).resolve().parents[2]
FONT0 = ROOT / 'guji-preview-grid/public/fonts/guji-plane0.ttf'
FONT2 = ROOT / 'guji-preview-grid/public/fonts/guji-plane2.ttf'
EVIDENCE = ROOT / 'docs/research/evidence/e71c'
FIGURES = ROOT / 'docs/research/figures/e71c'
RECIPE = ROOT / 'tools/dataset/font-sources/e71c-songti-v1.json'
SCAN = ROOT / 'tools/dataset/font-sources/e71c-scan-original.png'
MASK = ROOT / 'tools/dataset/font-sources/e71c-scan-mask.png'
CP = 0xE71C
IDS = '⿱卤𫶧'
VERSION = 1
TOP_CHAR, TOP_CP, TOP_IDS, TOP_FONT = '𠨄', '20A04', '⿱卤冋', 'guji-plane2.ttf'
BOTTOM_CHAR, BOTTOM_CP, BOTTOM_IDS, BOTTOM_FONT = '㐬', '342C', '⿱亠𠫝', 'guji-plane0.ttf'
ANALOG_CHAR, ANALOG_CP, ANALOG_IDS = '𤽇', '24F47', '⿱白𫶧'      # where the layout relations are measured
AXIS = 512.0          # the glyph's axis in the em
TOP = 848.0           # the anchor's top: an inserted glyph inherits the anchor's vmtx [1024, 22]
MIN_PART_GAP = 8.0    # the font leaves 10 between 白 and the 𫶧 under it (𤽇)
GATE = 4.5
COLORS = ['#2563a6', '#d43a2f', '#258054', '#e08a00', '#7a3fb5', '#0f9c9c']
IDS_NOTE = (
    '本地 CHISE 快照里没有 IDS 为 ⿱卤𫶧 的编码字；含 ⿱卤 的编码字只有 禼（下禸）、𠨄（下冋）、𱊺（下土）、𱊻（下豆），'
    '含 𫶧 的编码字没有一个上部是卤。站方与 ctext 把它写成描述式〈卤下巛〉，而原刻卤下是 𫶧 的三笔（丿、丨、带长尾的乚），不是巛；'
    '用户判定：「站方将该字写作〈卤下巛〉，不采用，应该是⿱卤𫶧」。IRG WS2024 库对 ⿱卤𫶧、卤𫶧、⿱卤 均 Record Not Found，'
    '含 𫶧 的三个候选（⿱𠫔𫶧、⿰忄⿱口𫶧、⿱𦍌𫶧）上面都不是卤。'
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
    hashes = {'internal': {BOTTOM_CP: compiled_sha(font0, BOTTOM_CHAR)},
              'external': {TOP_CP: compiled_sha(font2, TOP_CHAR), ANALOG_CP: compiled_sha(font2, ANALOG_CHAR)}}
    rebuilds(font2, TOP_CHAR)
    rebuilds(font2, ANALOG_CHAR)
    rebuilds(font0, BOTTOM_CHAR)
    if frozen is not None and hashes != frozen:
        raise ValueError('A donor changed since the recipe was frozen; review the source contours')
    return hashes


def frozen_hashes(recipe):
    return {'internal': recipe['donor_glyph_sha256'], 'external': recipe['external_donors'][0]['glyph_sha256']}


# --- which contours ------------------------------------------------------------------------------------------

def split_halves(recs):
    """(upper, lower, gap): the contours of a donor of two stacked halves, on either side of
    the widest vertical gap between the bottom edges of its contours."""
    boxes = [bbox(r) for r in recs]
    order = sorted(range(len(recs)), key=lambda i: boxes[i][1], reverse=True)
    width, k = max((boxes[order[j]][1] - boxes[order[j + 1]][1], j) for j in range(len(order) - 1))
    height = max(b[3] for b in boxes) - min(b[1] for b in boxes)
    if width < 0.25 * height:
        raise ValueError(f'No clear gap between two halves: the widest is {width:.0f} of {height:.0f}')
    return sorted(order[:k + 1]), sorted(order[k + 1:]), round(width, 2)


def frame_with_nested(recs, upper):
    """The contour of the upper half that holds the glyph's highest point, and the others of
    the half, each of which must lie inside its box."""
    boxes = [bbox(r) for r in recs]
    high = max(b[3] for b in boxes)
    frame = [i for i in upper if boxes[i][3] == high]
    if len(frame) != 1:
        raise ValueError(f'The highest point of the upper half is shared by contours {frame}')
    frame = frame[0]
    f = boxes[frame]
    inside = [i for i in upper if i != frame]
    for i in inside:
        b = boxes[i]
        if not (b[0] > f[0] and b[1] > f[1] and b[2] < f[2] and b[3] < f[3]):
            raise ValueError(f'Contour {i} of the upper half does not lie inside the frame {frame}: {b} against {f}')
    return frame, inside


def three_strokes(recs, lower):
    """(left, middle, right) of the lower half by the x-centre of each contour; the middle one
    must be the narrow vertical, the outer ones the widest to the left and to the right."""
    boxes = [bbox(r) for r in recs]
    by_x = sorted(lower, key=lambda i: (boxes[i][0] + boxes[i][2]) / 2)
    if len(by_x) != 3:
        raise ValueError(f'The lower half is {len(by_x)} contours, not three strokes')
    left, middle, right = by_x
    widths = {i: boxes[i][2] - boxes[i][0] for i in lower}
    if widths[middle] > 0.45 * min(widths[left], widths[right]):
        raise ValueError(f'The middle stroke is not the narrow one: {widths}')
    if boxes[left][0] != min(boxes[i][0] for i in lower) or boxes[right][2] != max(boxes[i][2] for i in lower):
        raise ValueError('The left stroke is not the leftmost, or the right stroke not the rightmost')
    return left, middle, right


def points_per_contour(font, ch):
    recs = contours(font, ch)
    return contour_counts(recs, list(range(len(recs))), Transform())


def pieces(font0, font2):
    """(top, bottom, middle stroke, facts): the upper half of 𠨄 and the lower half of 㐬, each
    as one recording of its contours, with the inventory of both donors."""
    trecs, brecs = contours(font2, TOP_CHAR), contours(font0, BOTTOM_CHAR)
    t_upper, t_lower, t_gap = split_halves(trecs)
    b_upper, b_lower, b_gap = split_halves(brecs)
    frame, nested = frame_with_nested(trecs, t_upper)
    left, middle, right = three_strokes(brecs, b_lower)
    tboxes, bboxes = [bbox(r) for r in trecs], [bbox(r) for r in brecs]
    # What is not taken of 𠨄 (冋) hangs under the frame: each of its contours starts at or
    # below the frame's bottom edge, give or take the thickness of a line the two may share.
    for i in t_lower:
        if tboxes[i][3] > tboxes[frame][1] + 0.05 * (tboxes[frame][3] - tboxes[frame][1]):
            raise ValueError(f'Contour {i} of 𠨄 rises above the bottom of the 卤: {tboxes[i]}')
    if min(bboxes[i][1] for i in b_lower) != min(b[1] for b in bboxes):
        raise ValueError('The lower half of 㐬 does not hold the lowest point of the glyph')
    # The halves are what they are said to be: 卤 has three contours, so has 𫶧.
    t_points, b_points = points_per_contour(font2, TOP_CHAR), points_per_contour(font0, BOTTOM_CHAR)
    lu, cheun = contours(font0, '卤'), contours(font2, '𫶧')
    if len(t_upper) != len(lu) or len(b_lower) != len(cheun):
        raise ValueError(f'The upper half of 𠨄 has {len(t_upper)} contours (卤 {len(lu)}); the lower half of 㐬 has {len(b_lower)} (𫶧 {len(cheun)})')
    facts = {
        'top_donor': {'char': TOP_CHAR, 'cp': f'U+{TOP_CP}', 'ids': TOP_IDS, 'font': TOP_FONT, 'contours': len(trecs),
                      'boxes': [[round(v, 1) for v in b] for b in tboxes], 'points': t_points,
                      'split_gap': t_gap, 'taken_top': t_upper, 'frame': frame, 'inside_the_frame': nested,
                      'not_taken': t_lower, 'part_not_taken': '冋'},
        'bottom_donor': {'char': BOTTOM_CHAR, 'cp': f'U+{BOTTOM_CP}', 'ids': BOTTOM_IDS, 'font': BOTTOM_FONT, 'contours': len(brecs),
                         'boxes': [[round(v, 1) for v in b] for b in bboxes], 'points': b_points,
                         'split_gap': b_gap, 'taken_bottom': b_lower, 'strokes_left_middle_right': [left, middle, right],
                         'not_taken': b_upper, 'part_not_taken': '亠、厶'},
        'cross_check': {'卤_in_plane0': {'contours': len(lu), 'points': points_per_contour(font0, '卤')},
                        '𫶧_in_plane2': {'contours': len(cheun), 'points': points_per_contour(font2, '𫶧')}},
    }
    return take(trecs, t_upper), take(brecs, b_lower), take(brecs, [middle]), facts


def analogue(font2):
    """The font's own relation between a box and the 𫶧 under it, measured on 𤽇 (⿱白𫶧):
    how far under the box's bottom edge the middle stroke starts, how far left of the box's
    centre it stands, and where the glyph's base is."""
    recs = contours(font2, ANALOG_CHAR)
    upper, lower, gap = split_halves(recs)
    frame, _nested = frame_with_nested(recs, upper)
    _left, middle, _right = three_strokes(recs, lower)
    boxes = [bbox(r) for r in recs]
    f, m = boxes[frame], boxes[middle]
    base = min(b[1] for b in boxes)
    if min(boxes[i][1] for i in lower) != base or max(b[3] for b in boxes) != f[3]:
        raise ValueError('𤽇 does not stand on its lower half, or does not culminate in its frame')
    return {'char': ANALOG_CHAR, 'cp': f'U+{ANALOG_CP}', 'ids': ANALOG_IDS, 'contours': len(recs), 'split_gap': gap,
            'frame_box': [round(v, 1) for v in f], 'middle_stroke_box': [round(v, 1) for v in m], 'base': round(base, 1),
            'clearance_under_the_box': round(f[1] - m[3], 2),
            'middle_left_of_the_box_centre': round((m[0] + m[2]) / 2 - (f[0] + f[2]) / 2, 2)}


# --- layout ---------------------------------------------------------------------------------------------------

def placement(top, bottom, middle, facts, rel):
    """(affine of the top, affine of the bottom, facts): native donor coordinates into the
    glyph's. Across: the frame of the 卤 centred on the axis, the middle stroke of the 𫶧 as
    far left of it as in 𤽇. Down: the 卤 keeps its height; the 𫶧 keeps its width and stroke
    weights, its height reduced to stand on the base of 𤽇 with its middle stroke as far
    under the 卤 as the one of 𤽇 is under the 白. Then the whole puts the top on 848."""
    f = facts['top_donor']['boxes'][facts['top_donor']['frame']]
    low = min(facts['bottom_donor']['boxes'][i][1] for i in facts['bottom_donor']['taken_bottom'])
    scale_y = (f[1] - rel['clearance_under_the_box'] - rel['base']) / (facts['bottom_donor']['boxes'][facts['bottom_donor']['strokes_left_middle_right'][1]][3] - low)
    if not 0.5 < scale_y <= 1.0:
        raise ValueError(f'The 𫶧 would have to be reduced to {scale_y:.3f} of its height')
    top_part = Transform(1, 0, 0, 1, AXIS - (f[0] + f[2]) / 2, 0)
    m = facts['bottom_donor']['boxes'][facts['bottom_donor']['strokes_left_middle_right'][1]]
    bottom_part = Transform(1, 0, 0, scale_y, AXIS + rel['middle_left_of_the_box_centre'] - (m[0] + m[2]) / 2, rel['base'] - scale_y * low)
    t, b, mid = moved(top, top_part), moved(bottom, bottom_part), moved(middle, bottom_part)
    tb, bb, mb = bbox(t), bbox(b), bbox(mid)
    under, left = tb[1] - mb[3], (mb[0] + mb[2]) / 2 - (tb[0] + tb[2]) / 2
    if abs(under - rel['clearance_under_the_box']) > 0.01 or abs(left - rel['middle_left_of_the_box_centre']) > 0.01:
        raise ValueError(f'The 𫶧 is not where 𤽇 keeps it: under {under:.2f} against {rel["clearance_under_the_box"]}, left {left:.2f} against {rel["middle_left_of_the_box_centre"]}')
    scale = TOP / tb[3]
    whole = Transform(scale, 0, 0, scale, AXIS * (1 - scale), TOP - scale * tb[3])
    t, b, mid = moved(top, whole.transform(top_part)), moved(bottom, whole.transform(bottom_part)), moved(middle, whole.transform(bottom_part))
    tb, bb, mb = bbox(t), bbox(b), bbox(mid)
    layout = {'top_keeps_its_height': True,
               'top_box_native_units': [round(v, 2) for v in facts['top_donor']['boxes'][facts['top_donor']['frame']]],
               'bottom_height_scale': round(scale_y, 4), 'bottom_width_kept': True,
               'bottom_native_height': round(bbox(bottom)[3] - low, 2),
               'middle_stroke_top_under_the_lu_native_units': round(under, 2),
               'middle_stroke_left_of_the_lu_centre_native_units': round(left, 2),
               'base_native_units': round(bbox(moved(bottom, bottom_part))[1], 2), 'common': [round(scale, 4)],
               'part_boxes_in_the_glyph': [[round(v, 2) for v in tb], [round(v, 2) for v in bb]],
               'bottom_height_in_the_glyph': round(bb[3] - bb[1], 2), 'glyph_top_and_base': [round(tb[3], 2), round(bb[1], 2)]}
    return whole.transform(top_part), whole.transform(bottom_part), layout


def build(font0, font2):
    """The glyph, its parts as recipe components, the inventory facts, the layout facts, the
    relations measured on the analogue, and the distance between the parts."""
    verify_donors(font0, font2)
    top, bottom, middle, facts = pieces(font0, font2)
    rel = analogue(font2)
    top_tf, bottom_tf, layout = placement(top, bottom, middle, facts, rel)
    plan = [
        (TOP_CHAR, TOP_FONT, facts['top_donor']['taken_top'], top, top_tf, '上部（𠨄的卤：⺊连着框是一条轮廓，框内㐅两条）', COLORS[0]),
        (BOTTOM_CHAR, BOTTOM_FONT, facts['bottom_donor']['taken_bottom'], bottom, bottom_tf, '下部（㐬的𫶧：丿、丨、带长尾的乚三条轮廓）', COLORS[1]),
    ]
    parts, pen = [], TTGlyphPen(None)
    for char, font_name, indices, source, transform, role, color in plan:
        if transform.xx * transform.yy - transform.xy * transform.yx <= 0:
            raise ValueError('Reflected source component')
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
    donor_font = {TOP_FONT: font2, BOTTOM_FONT: font0}
    alone = [n for p, (char, font_name, indices, _s, _t, _r, _c) in zip(parts, plan)
             for n in contour_counts(contours(donor_font[font_name], char), indices, Transform(*p['transform']))]
    if glyph.numberOfContours != len(taken) or counts != alone:
        raise ValueError(f'{len(taken)} contours were taken and the glyph has {glyph.numberOfContours}; points per contour {counts} against {alone}')
    if abs(glyph.yMax - TOP) > 0.5 or glyph.xMin < 0 or glyph.xMax > 1024:
        raise ValueError('yMax must stay 848 to inherit the anchor vertical origin; the glyph must sit in the em')
    upper, lower = parts
    gap = _distance(moved(take(contours(font2, upper['source_char']), upper['contours']), Transform(*upper['transform'])),
                    moved(take(contours(font0, lower['source_char']), lower['contours']), Transform(*lower['transform'])))
    if gap < MIN_PART_GAP:
        raise ValueError(f'The parts touch or overlap: {gap:.2f}')
    return glyph, parts, facts, layout, rel, round(gap, 2)


def make_recipe(font0, font2, hashes):
    glyph, parts, facts, layout, rel, gap = build(font0, font2)
    return {
        'schema': 2, 'scheme': 'compose',
        'construction': f'lu-of-u{TOP_CP.lower()}-over-the-lower-half-of-u{BOTTOM_CP.lower()}',
        'revision': VERSION,
        'description': f'U+{CP:04X}：康熙 @734 𠧼条「【字彙補】古文粟字。註詳米部六畫。亦作X𥹟。」里的{IDS}，𠨄的卤之下是㐬的𫶧；仅小字，完整构形不得用描述式〈卤下巛〉或两个字符代替。',
        'units_per_em': 1024, 'font': 'guji-plane0.ttf',
        'generator': 'tools/dataset/guji_lu_liu_components.py',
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
            'max_chamfer': GATE, 'min_component_gap_units': MIN_PART_GAP,
            'measured_min_component_distance_units': gap,
            'taken': {f'top_of_{TOP_CHAR}': facts['top_donor']['taken_top'], f'bottom_of_{BOTTOM_CHAR}': facts['bottom_donor']['taken_bottom']},
            'layout': layout,
            'measured_on': {k: v for k, v in rel.items()},
            'note': ('One contour in the glyph for every contour taken, with as many points as the donor has. '
                     f"The top is the 卤 of 𠨄 at its own size and height. The bottom is the 𫶧 of 㐬 with its width and stroke weights kept, "
                     f"its height scaled to {layout['bottom_height_scale']} so that it stands on the base of 𤽇 and its middle stroke is as far "
                     'under the 卤 as the one of 𤽇 is under the 白. The whole is scaled to put the top on 848. '
                     'The scan score is a regression tripwire, not a target (see chamfer-calibration.json).'),
        },
        'note': (f'Two complete native components: the top is every contour of 𠨄 above its lower half (the frame of the 卤 and the two strokes inside it), '
                 f'the bottom is every contour of 㐬 below its upper half (the three strokes of the 𫶧). Which contours those are is derived from each '
                 'donor (split at the widest gap, then checked against the structure) and asserted.'),
    }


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


def contour_figure(font0, font2, glyph, parts, facts, rel):
    """The two donors with every contour numbered, the analogue the layout is measured on, and
    the glyph with its parts in their colours."""
    image = Image.new('RGB', (2280, 500), 'white')
    d = ImageDraw.Draw(image)
    S = 0.36
    t, b = facts['top_donor'], facts['bottom_donor']
    result = [moved(take(contours(font2 if p['source_font'] == TOP_FONT else font0, p['source_char']), p['contours']), Transform(*p['transform'])) for p in parts]
    panels = [
        (f'𠨄 U+{TOP_CP}：{t["contours"]} 条轮廓', contours(font2, TOP_CHAR), True),
        (f'㐬 U+{BOTTOM_CP}：{b["contours"]} 条轮廓', contours(font0, BOTTOM_CHAR), True),
        (f'𤽇 U+{ANALOG_CP}：量关系', contours(font2, ANALOG_CHAR), True),
        (f'U+{CP:04X}：上部 3 条、下部 3 条', result, False),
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
    d.text((20, 462), f"𠨄 取 {t['taken_top']}（卤：第 {t['frame']} 条是框，第 {t['inside_the_frame']} 条在框内），冋（第 {t['not_taken']} 条）不取；"
                      f"㐬 取 {b['taken_bottom']}（𫶧 三笔），亠、厶（第 {b['not_taken']} 条）不取。"
                      f"𤽇 里白框下沿到中竖顶端 {rel['clearance_under_the_box']}，中竖偏框心 {rel['middle_left_of_the_box_centre']}，底边 {rel['base']}。",
           font=label_font(16), fill='#444')
    image.save(FIGURES / 'contours-e71c.png')


def preview(font0, font2, glyph, parts, facts, rel):
    FIGURES.mkdir(parents=True, exist_ok=True)
    font_bytes = production_bytes(glyph)
    image = Image.new('RGB', (1360, 340), '#f8f6f1')
    draw = ImageDraw.Draw(image)
    labels = ['734 页原刻', '𠨄（取上半：卤）', '㐬（取下半：𫶧）', '𤽇（量关系）', f'组合 U+{CP:04X}']
    faces = [None, ImageFont.truetype(str(FONT2), 212), ImageFont.truetype(str(FONT0), 212), ImageFont.truetype(str(FONT2), 212),
             ImageFont.truetype(BytesIO(font_bytes), 212)]
    chars = [None, TOP_CHAR, BOTTOM_CHAR, ANALOG_CHAR, chr(CP)]
    for i, label in enumerate(labels):
        x = 136 + i * 272
        draw.text((x, 28), label, font=label_font(19), fill='#222', anchor='mm')
        if i == 0:
            scan = Image.open(SCAN).convert('RGB')
            scan = scan.resize((round(scan.width * 242 / scan.height), 242))
            image.paste(scan, (x - scan.width // 2, 70))
        else:
            draw.text((x, 185), chars[i], font=faces[i], fill='#222', anchor='mm')
    image.save(FIGURES / 'result-comparison-e71c.png')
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
    small.save(FIGURES / 'small-text-context-e71c.png')
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><g transform="matrix(1 0 0 -1 0 870)">'
    svg += ''.join(f'<path d="{p["path"]}" fill="{p["color"]}"/>' for p in parts)
    (FIGURES / 'components-e71c.svg').write_text(svg + '</g></svg>\n')
    contour_figure(font0, font2, glyph, parts, facts, rel)


def calibrate(font0, font2, glyph, parts):
    """Record the scan metric's limits without changing production fonts: the composition
    against the woodblock, next to its own halves alone (the reserved slots E702 and E703
    hold them in a scratch copy), the two donors and the analogue."""
    from guji_pua_patch import chamfer, norm_ink
    top, bottom, _middle, _facts = pieces(font0, font2)
    top_tf, bottom_tf = (Transform(*p['transform']) for p in parts)
    face = ImageFont.truetype(BytesIO(scratch_with([
        (CP, glyph), (0xE702, _alone(top, top_tf, font0)), (0xE703, _alone(bottom, bottom_tf, font0))])), 220)
    mask = norm_ink(np.asarray(Image.open(MASK).convert('L')) < 128)
    rows = [('composition', chr(CP), face), ('top-only', chr(0xE702), face), ('bottom-only', chr(0xE703), face),
            (f'{TOP_CHAR}-top-donor', TOP_CHAR, ImageFont.truetype(str(FONT2), 220)),
            (f'{BOTTOM_CHAR}-bottom-donor', BOTTOM_CHAR, ImageFont.truetype(str(FONT0), 220)),
            (f'{ANALOG_CHAR}-the-analogue', ANALOG_CHAR, ImageFont.truetype(str(FONT2), 220))]
    scores = {}
    for label, ch, f in rows:
        image = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(image).text((44, 44), ch, font=f, fill=0)
        scores[label] = round(float(chamfer(norm_ink(np.asarray(image) < 128), mask)), 3)
    output = EVIDENCE / 'chamfer-calibration.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'method': 'norm_ink128 and PIL220 at (44,44), matching the patcher; scratch copies in memory only',
        'gate': GATE, 'scores': scores, 'decision': DECISION,
    }, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'scores': scores}, ensure_ascii=False))


DECISION = (
    'The scan score is a regression tripwire here, not a target: the glyph follows the small font, '
    'not the woodblock (user rule, 2026-11-26). The woodblock prints 卤 over the three strokes of 𫶧 in one cell; '
    'the font keeps the 卤 of 𠨄 at its own size and height, and gives the 𫶧 of 㐬 the space under it with the middle '
    'stroke as far under the 卤 as in 𤽇, its height reduced and its width kept. '
    'The gate rejects a missing part (top-only and bottom-only are recorded as controls).'
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write-recipe', action='store_true')
    parser.add_argument('--query', help='write the rough composition to this directory as the sweep query')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--calibrate', action='store_true')
    args = parser.parse_args()
    with TTFont(FONT0, recalcTimestamp=False) as font0, TTFont(FONT2, recalcTimestamp=False) as font2:
        hashes = verify_donors(font0, font2)
        if not args.write_recipe and RECIPE.exists():
            verify_donors(font0, font2, frozen_hashes(json.loads(RECIPE.read_text(encoding='utf-8'))))
        glyph, parts, facts, layout, rel, gap = build(font0, font2)
        if args.write_recipe:
            RECIPE.write_text(json.dumps(make_recipe(font0, font2, hashes), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        elif RECIPE.exists():
            if json.loads(RECIPE.read_text(encoding='utf-8')) != make_recipe(font0, font2, hashes):
                raise SystemExit(f'Rebuilt recipe differs from frozen data: {RECIPE.name}')
        else:
            print(f'No frozen recipe at {RECIPE.name} yet; this is the rough composition')
        print(json.dumps({'cp': f'U+{CP:04X}', 'digest': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(),
                          'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                          'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax], 'gap': gap,
                          'taken': {'top': facts['top_donor']['taken_top'], 'bottom': facts['bottom_donor']['taken_bottom']},
                          'layout': layout, 'measured_on': rel}, ensure_ascii=False))
        if args.query:
            out = Path(args.query)
            out.mkdir(parents=True, exist_ok=True)
            path = out / 'rough-e71c.png'
            render_query(scratch_with([(CP, glyph)])).save(path)
            print('wrote', path)
        if args.preview:
            preview(font0, font2, glyph, parts, facts, rel)
        if args.calibrate:
            calibrate(font0, font2, glyph, parts)


if __name__ == '__main__':
    main()
