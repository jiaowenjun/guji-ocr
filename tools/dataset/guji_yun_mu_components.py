#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rebuild U+E71E ⿱㔽木 from small-font components.

The form the woodblock of @734 prints in the 𠨁 entry after the first 「又作」 form
(「【字林】與禼同。蟲名。又人名。又作X〈㔽下木〉。」). The station and ctext print it as the
description 〈㔽下木〉; the user gave its make: 㔽 without its bottom horizontal, and a 木 whose
top meets the bottom of the 口 inside 㔽.

Both donors are in plane0: 㔽 U+353D (⺊ over 回, one contour for the ⺊ joined to the outer frame,
one for the hole of 回, two for the inner 口) and 木 U+6728. The bottom horizontal of 回 is one
straight edge of the outer contour; taking it out is derived and asserted: the hole must be an
axis-aligned rectangle, the outer contour must have exactly one straight edge from the hole's
right wall to its left wall below the hole, and that edge is replaced by a detour along the hole
(wall, top line, wall). The hole is dropped: the frame is open at the bottom, the inner 口 stays.

How the two are placed follows the characters of this font that stack a box over a 木, 桌 and 呆:
the 木 keeps its width and is pressed down, the box is narrower than the 木 and centred on the
vertical of the 木. The user's relation is kept literally: the top of the 木 meets the bottom line
of the inner 口 (measured on the contour), it does not enter it as it does in 桌 and 呆.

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
from fontTools.pens.recordingPen import DecomposingRecordingPen, RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

from guji_bu_jiong_wen_components import label_font
from guji_bu_ri_stack_components import _outline, contour_counts, scratch_with, take
from guji_double_bu_rou_components import hcross, vcross
from guji_ge_bi_components import _distance
from guji_songti_components import bbox, contours, moved

ROOT = Path(__file__).resolve().parents[2]
FONT0 = ROOT / 'guji-preview-grid/public/fonts/guji-plane0.ttf'
EVIDENCE = ROOT / 'docs/research/evidence/e71e'
FIGURES = ROOT / 'docs/research/figures/e71e'
RECIPE = ROOT / 'tools/dataset/font-sources/e71e-songti-v1.json'
SCAN = ROOT / 'tools/dataset/font-sources/e71e-scan-original.png'
MASK = ROOT / 'tools/dataset/font-sources/e71e-scan-mask.png'
CP = 0xE71E
IDS = '⿱㔽木'
REF_IDS = '⿱⺊回'
YUN_CHAR, YUN_CP = '㔽', '353D'
MU_CHAR, MU_CP = '木', '6728'
ANALOGUES = (('桌', '684C'), ('呆', '5446'))     # a box over a 木 in this font: where the relations are measured
HEADWORD, HEADWORD_CP = '𠨁', '20A01'
AXIS = 512.0          # the ink of the glyph is centred on this in the em
TOP = 848.0           # the anchor's top: an inserted glyph inherits the anchor's vmtx [1024, 22]
BASE = -130.0         # the base of 㔽 in plane0: the feet of the 木 end here
UPPER = 0.575         # 㔽 at this scale: its frame comes about as wide as the box of 桌 and 呆 against the 木
MU_ACROSS = 1.0       # the 木 keeps its width, as it does in 桌 and 呆
TOUCH_UP_TO = 0.5     # the top of the 木 meets the bottom line of the inner 口: at most this far apart
GATE = 4.5
COLORS = ['#2563a6', '#d43a2f', '#258054', '#e08a00']
IDS_NOTE = (
    '本地 CHISE 快照里没有 IDS 为 ⿱┽木 的编码字，也没有任何含 㔽木、⿱㔽 或 ⿳卝口木 的 IDS。㔽 U+353D 自己是 ⿱⺊回，木 U+6728；'
    '站方与 ctext 把它写成描述式〈㔽下木〉；用户给出构形：「㔽字去掉底部的横画，木字顶部与㔽内的口的底部相接」。'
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
    hashes = {YUN_CP: compiled_sha(font0, YUN_CHAR), MU_CP: compiled_sha(font0, MU_CHAR)}
    rebuilds(font0, YUN_CHAR)
    rebuilds(font0, MU_CHAR)
    if frozen is not None and hashes != frozen:
        raise ValueError('A donor changed since the recipe was frozen; review the source contours')
    return hashes


def frozen_hashes(recipe):
    return recipe['donor_glyph_sha256']


def rectangle(pen):
    """(x0, x1, y0, y1) of a contour that is an axis-aligned rectangle, else None."""
    ops = pen.value
    if [op for op, _ in ops] != ['moveTo', 'lineTo', 'lineTo', 'lineTo', 'closePath'] or any(len(pts) != 1 for op, pts in ops[:-1]):
        return None
    xs, ys = {pts[0][0] for op, pts in ops[:-1]}, {pts[0][1] for op, pts in ops[:-1]}
    return (min(xs), max(xs), min(ys), max(ys)) if len(xs) == 2 and len(ys) == 2 else None


def open_frame(outer, hole_box):
    """The outer contour of 㔽 with its bottom horizontal taken out: the one straight edge that
    runs from the hole's right wall to its left wall below the hole is replaced by a detour up the
    right wall of the hole, along its top and down its left wall. Every other segment is kept."""
    x0, x1, y0, _y1 = hole_box
    out, current, hits = RecordingPen(), None, []
    for i, (op, pts) in enumerate(outer.value):
        if op in ('lineTo', 'qCurveTo') and pts and pts[-1] is not None:
            if op == 'lineTo' and len(pts) == 1 and current is not None and (current[0], pts[0][0], pts[0][1]) == (x1, x0, current[1]) and pts[0][1] < y0:
                hits.append(i)
                out.lineTo((x1, hole_box[3]))
                out.lineTo((x0, hole_box[3]))
            current = pts[-1]
        elif op == 'closePath':
            current = None
        out.value.append((op, pts))
    if len(hits) != 1:
        raise ValueError(f'The bottom horizontal is not one straight edge of the outer contour: {len(hits)} candidates')
    return out, hits[0]


def pieces(font0):
    """(open frame, inner 口, 木, facts). Which contours are which is derived and asserted."""
    recs = contours(font0, YUN_CHAR)
    boxes = [bbox(r) for r in recs]
    if len(recs) != 4:
        raise ValueError(f'㔽 does not have the four contours expected: {len(recs)}')
    hole_box = rectangle(recs[1])
    if hole_box is None:
        raise ValueError('The second contour of 㔽 is not the rectangular hole of 回')
    inside = [i for i in (2, 3) if hole_box[0] < boxes[i][0] and boxes[i][2] < hole_box[1] and hole_box[2] < boxes[i][1] and boxes[i][3] < hole_box[3]]
    if inside != [2, 3] or not (boxes[3][0] > boxes[2][0] and boxes[3][2] < boxes[2][2] and boxes[3][1] > boxes[2][1] and boxes[3][3] < boxes[2][3]):
        raise ValueError('The third and fourth contours of 㔽 are not a 口 with its hole inside the frame')
    frame, at = open_frame(recs[0], hole_box)
    kou = take(recs, [2, 3])
    kou_mid = (boxes[2][0] + boxes[2][2]) / 2
    kou_bottom = vcross(recs[2], kou_mid)[0]             # the bottom line of the 口, away from its flared corners
    frame_at = hcross(recs[0], (hole_box[2] + hole_box[3]) / 2)
    if len(frame_at) != 2 or hole_box[0] - 60 > frame_at[0] or frame_at[1] > hole_box[1] + 60:
        raise ValueError(f'The outer contour is not a frame around the hole at mid-height: {frame_at}')
    mu = contours(font0, MU_CHAR)
    if len(mu) != 1:
        raise ValueError(f'木 is {len(mu)} contours, not one')
    mu_axis = (hcross(mu[0], 700)[0] + hcross(mu[0], 700)[1]) / 2
    facts = {
        'yun': {'char': YUN_CHAR, 'cp': f'U+{YUN_CP}', 'ids': REF_IDS, 'contours': 4,
                'boxes': [[round(v, 1) for v in b] for b in boxes], 'points': contour_counts(recs, [0, 1, 2, 3], Transform()),
                'hole_box': [round(v, 1) for v in hole_box], 'bottom_edge_op_index': at, 'points_after_cut': len(frame.value),
                'frame_inner_edges_at_mid_height': [round(v, 1) for v in frame_at], 'frame_axis': round((frame_at[0] + frame_at[1]) / 2, 2),
                'inner_kou': {'contours': [2, 3], 'bottom_line_y': kou_bottom, 'mid_x': kou_mid}},
        'mu': {'char': MU_CHAR, 'cp': f'U+{MU_CP}', 'contours': 1, 'box': [round(v, 1) for v in bbox(mu[0])],
               'points': contour_counts(mu, [0], Transform()), 'vertical_at_axis': [round(v, 1) for v in vcross(mu[0], mu_axis)], 'axis': round(mu_axis, 2)},
    }
    return frame, kou, mu[0], facts


def bar_removed(font0, frame, kou, y_under):
    """Ink test of the cut, on a 512 px rendering: the open frame with the inner 口 is 㔽 minus the
    bottom horizontal of 回 and nothing else."""
    def glyph(items):
        pen = TTGlyphPen(None)
        for rec in items:
            rec.replay(pen)
        g = pen.glyph()
        g.recalcBounds(font0['glyf'])
        return g
    whole, cut = glyph(contours(font0, YUN_CHAR)), glyph([frame, kou])
    blob = scratch_with([(0xE720, whole), (0xE721, cut)])
    face = ImageFont.truetype(BytesIO(blob), 512)
    s, ox, oy = 512 / 1024, 40, 600

    def ink(cp):
        image = Image.new('L', (640, 640), 255)
        ImageDraw.Draw(image).text((ox, oy), chr(cp), font=face, fill=0, anchor='ls')
        return np.asarray(image) < 128
    a, b = ink(0xE720), ink(0xE721)
    bar = np.zeros_like(a)
    x0, x1, y0, _y1 = pieces_hole(font0)
    import math
    px = (math.floor(ox + x0 * s), math.floor(oy - y0 * s), math.ceil(ox + x1 * s), math.ceil(oy - y_under * s))   # outwards: whole rows of the bar
    bar[px[1]:px[3], px[0]:px[2]] = True
    lost_elsewhere, added = int((a & ~b & ~bar).sum()), int((b & ~a).sum())
    if lost_elsewhere > 12 or added > 12:
        raise ValueError(f'The cut is not the bottom horizontal alone: {lost_elsewhere} px of 㔽 lost elsewhere, {added} px added')
    return {'rendering': '512 px on an alphabetic baseline at (40, 600)', 'ink_㔽_px': int(a.sum()), 'ink_cut_px': int(b.sum()),
            'bar_px': [round(v / s, 1) for v in (x0, y_under, x1, y0)], 'lost_inside_the_bar_px': int((a & ~b & bar).sum()),
            'lost_elsewhere_px': lost_elsewhere, 'added_px': added}


def pieces_hole(font0):
    box = rectangle(contours(font0, YUN_CHAR)[1])
    if box is None:
        raise ValueError('The second contour of 㔽 is not the rectangular hole of 回')
    return box


def placement(frame, kou, mu, facts):
    """([(contour, affine)] × 3, facts): native donor coordinates into the glyph's. 㔽 at UPPER,
    centred on the vertical of the 木; the 木 at its own width, pressed down as far as it takes for
    its top to meet the bottom line of the inner 口 and its feet to end on the base of 㔽. The
    whole is moved to put the top on 848 and the ink on the axis."""
    y, m = facts['yun'], facts['mu']
    s_u, sx = UPPER, MU_ACROSS
    tx = m['axis'] - s_u * y['frame_axis']
    lift = TOP - y['boxes'][0][3] * s_u
    span = m['vertical_at_axis'][1] - m['vertical_at_axis'][0]
    top_of_mu = lift + s_u * y['inner_kou']['bottom_line_y']
    sy = (top_of_mu - BASE) / span
    ty = top_of_mu - sy * m['vertical_at_axis'][1]
    placed = [(frame, Transform(s_u, 0, 0, s_u, tx, lift)), (kou, Transform(s_u, 0, 0, s_u, tx, lift)), (mu, Transform(sx, 0, 0, sy, 0, ty))]
    boxes = [bbox(moved(frame, placed[0][1])), bbox(moved(mu, placed[2][1]))]
    shift = AXIS - (min(b[0] for b in boxes) + max(b[2] for b in boxes)) / 2
    placed = [(rec, Transform(1, 0, 0, 1, shift, 0).transform(tf)) for rec, tf in placed]
    layout = {'upper_scale': s_u, 'mu_scale': [sx, round(sy, 4)], 'mu_axis_on_frame_axis': True,
              'top_of_mu': 'the bottom line of the inner 口 of 㔽 (kept literally: it meets it and does not enter it)',
              'reference_top_and_base': [TOP, BASE], 'common_shift_x': round(shift, 2),
              'measured_on_㔽': {'top': y['boxes'][0][3], 'inner_kou_bottom_line': y['inner_kou']['bottom_line_y'], 'feet': y['boxes'][0][1]},
              'measured_on_木': {'vertical_top': m['vertical_at_axis'][1], 'feet': m['vertical_at_axis'][0], 'axis': m['axis']}}
    return placed, layout


def build(font0):
    """The glyph, its parts as recipe components, the inventory facts, the layout facts, and the
    two distances that say where the 木 stands."""
    verify_donors(font0)
    frame, kou, mu, facts = pieces(font0)
    mid = (facts['yun']['hole_box'][0] + facts['yun']['hole_box'][1]) / 2
    cut = bar_removed(font0, frame, kou, vcross(contours(font0, YUN_CHAR)[0], mid)[0])
    placed, layout = placement(frame, kou, mu, facts)
    recs = {YUN_CHAR: contours(font0, YUN_CHAR), MU_CHAR: contours(font0, MU_CHAR)}
    sources = [frame, take(recs[YUN_CHAR], [2, 3]), recs[MU_CHAR][0]]
    plan = [
        (YUN_CHAR, [0], '上部（㔽的外框与⺊，去掉底横）', COLORS[0]),
        (YUN_CHAR, [2, 3], '㔽里的小口', COLORS[1]),
        (MU_CHAR, [0], '木（原宽，压低）', COLORS[2]),
    ]
    parts, pen = [], TTGlyphPen(None)
    for i, (char, indices, role, color) in enumerate(plan):
        source, (_rec, transform) = sources[i], placed[i if i < 2 else 2]
        if transform.xx * transform.yy - transform.xy * transform.yx <= 0:
            raise ValueError('Reflected source component')
        if bbox(take(recs[char], indices)) != bbox(source):
            raise ValueError(f'{char}: the contour placed is not contour {indices} of the donor')
        result = moved(source, transform)
        result.replay(pen)
        src, dst = SVGPathPen(None), SVGPathPen(None)
        source.replay(src)
        result.replay(dst)
        parts.append({'source_char': char, 'codepoint': f'U+{ord(char):X}', 'source_font': 'guji-plane0.ttf',
                      'contours': list(indices), 'role': role, 'color': color,
                      'source_bounds': list(bbox(source)), 'bounds': list(bbox(result)), 'transform': list(transform),
                      'extraction': ('the outer contour of 㔽 with its bottom horizontal taken out: the one straight edge under the '
                                     'hole replaced by a detour along the hole; no other segment moved, no trimming, mirroring, '
                                     'redrawing or union' if i == 0 else
                                     'complete contours; one positive affine per component; no trimming, mirroring, redrawing or union'),
                      'source_path': src.getCommands(), 'path': dst.getCommands()})
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    ends = list(glyph.endPtsOfContours)
    counts = [ends[0] + 1] + [ends[i] - ends[i - 1] for i in range(1, len(ends))]
    alone = (contour_counts([sources[0]], [0], Transform(*parts[0]['transform'])) + contour_counts(recs[YUN_CHAR], [2, 3], Transform(*parts[1]['transform']))
             + contour_counts([sources[2]], [0], Transform(*parts[2]['transform'])))
    if glyph.numberOfContours != 4 or counts != alone:
        raise ValueError(f'4 contours were taken and the glyph has {glyph.numberOfContours}; points per contour {counts} against {alone}')
    if abs(glyph.yMax - TOP) > 0.5 or glyph.xMin < 0 or glyph.xMax > 1024:
        raise ValueError('yMax must stay 848 to inherit the anchor vertical origin; the glyph must sit in the em')
    mu_ink = moved(sources[2], Transform(*parts[2]['transform']))
    kou_ink = moved(take(recs[YUN_CHAR], [2]), Transform(*parts[1]['transform']))
    frame_ink = moved(sources[0], Transform(*parts[0]['transform']))
    to_kou, to_frame = _distance(mu_ink, kou_ink), _distance(mu_ink, frame_ink)
    kou_line = layout['reference_top_and_base'][0] - UPPER * (facts['yun']['boxes'][0][3] - facts['yun']['inner_kou']['bottom_line_y'])
    sy, ty = placed[2][1].yy, placed[2][1].dy
    axis_top = sy * facts['mu']['vertical_at_axis'][1] + ty          # the top of the vertical where its axis meets it
    tip = bbox(mu_ink)[3] - axis_top                                   # the serif tip of the vertical rises above that
    tip_native = facts['mu']['box'][3] - facts['mu']['vertical_at_axis'][1]
    if to_kou > TOUCH_UP_TO or abs(axis_top - kou_line) > 0.01 or tip > sy * tip_native + 0.01:
        raise ValueError(f'The top of the 木 does not meet the bottom line of the inner 口: {to_kou:.2f}, axis top {axis_top:.2f} against {kou_line:.2f}')
    return (glyph, parts, {'yun': facts['yun'], 'mu': facts['mu'], 'the_cut': cut}, layout,
            {'mu_to_inner_kou': round(to_kou, 2), 'mu_to_frame': round(to_frame, 2),
             'inner_kou_bottom_line': round(kou_line, 2), 'mu_axis_top': round(axis_top, 2),
             'mu_tip_above_the_line': round(tip, 2), 'mu_tip_native': tip_native,
             'feet_of_the_frame': round(bbox(frame_ink)[1], 2), 'feet_of_the_mu': round(bbox(mu_ink)[1], 2)})


def make_recipe(font0, hashes):
    glyph, parts, facts, layout, dist = build(font0)
    return {
        'schema': 2, 'scheme': 'compose',
        'construction': 'yun-without-its-bottom-bar-over-a-wood',
        'revision': 1,
        'description': (f'U+{CP:04X}：康熙 @734 𠨁条「【字林】與禼同。蟲名。又人名。又作X〈㔽下木〉。」里的{IDS}；'
                        '㔽去掉底部的横画，木的顶部接在㔽里小口的底边上；仅小字，完整构形不得用描述式〈㔽下木〉代替。'),
        'units_per_em': 1024, 'font': 'guji-plane0.ttf',
        'generator': 'tools/dataset/guji_yun_mu_components.py',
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
            'taken': {'outer_frame_of_㔽_without_its_bottom_bar': [0], 'inner_kou_of_㔽': [2, 3], 'mu_whole': [0]},
            'layout': layout,
            'reference': facts['yun'], 'mu': facts['mu'], 'the_cut': facts['the_cut'],
            'analogue_note': ('桌 and 呆 are the characters of this font that stack a box over a 木: there the 木 keeps its width '
                              'and is pressed down, and its vertical enters the bottom bar of the box; here it only meets the '
                              'bottom line of the inner 口 (the user\'s relation).'),
            'note': ('One contour in the glyph for every contour taken, with as many points as the donor has (the frame two more: '
                     'the detour). 㔽 at UPPER of its size, centred on the vertical of the 木; the 木 at its own width, pressed down '
                     'so that its top meets the bottom line of the inner 口 and its feet end on the base of 㔽; the top on 848. '
                     'The scan score is a regression tripwire, not a target (see chamfer-calibration.json).'),
        },
        'note': ('The outer contour of 㔽 with its bottom horizontal taken out, the inner 口 of 㔽 (two contours) and the whole 木. '
                 'Which contours those are and where the bar is cut is derived from the donors and asserted.'),
    }


# --- views -------------------------------------------------------------------------------------------------

_LABEL_FACES = None


def label(draw, xy, text, size, fill='#222', anchor='mm'):
    """A label drawn character by character: STHeiti, else plane0, else plane2 (㔽 is not in the system font)."""
    global _LABEL_FACES
    if _LABEL_FACES is None:
        faces = [(ImageFont.truetype('/System/Library/Fonts/STHeiti Medium.ttc', size), None)]
        for name in ('guji-plane0.ttf', 'guji-plane2.ttf'):
            with TTFont(ROOT / 'guji-preview-grid/public/fonts' / name) as font:
                faces.append((ImageFont.truetype(str(ROOT / 'guji-preview-grid/public/fonts' / name), size), set(font.getBestCmap())))
        _LABEL_FACES = faces
    def face_of(ch):
        return next(((f, cm) for f, cm in _LABEL_FACES if cm is None or ord(ch) in cm), (_LABEL_FACES[0][0], None))
    width = sum(face_of(ch)[0].getlength(ch) for ch in text)
    x = xy[0] - (width / 2 if anchor[0] == 'm' else width if anchor[0] == 'r' else 0)
    for ch in text:
        face, cm = face_of(ch)
        draw.text((x, xy[1]), ch, font=face, fill=fill, anchor='l' + anchor[1])
        x += face.getlength(ch)
    return width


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


def preview(font0, glyph, parts, layout):
    FIGURES.mkdir(parents=True, exist_ok=True)
    frame, kou, mu, _facts = pieces(font0)
    cut = glyph_of(font0, [frame, kou])
    blob = scratch_with([(CP, glyph), (0xE720, cut)])
    image = Image.new('RGB', (1630, 340), '#f8f6f1')
    draw = ImageDraw.Draw(image)
    labels = ['734 页原刻', '㔽 去掉底横（留里面的小口）', '木（供体原样）', '㔽（供体原样）', '桌、呆（同类字）', f'组合 U+{CP:04X}']
    faces = [None, ImageFont.truetype(BytesIO(blob), 212), ImageFont.truetype(str(FONT0), 212), ImageFont.truetype(str(FONT0), 212),
             ImageFont.truetype(str(FONT0), 150), ImageFont.truetype(BytesIO(blob), 212)]
    chars = [None, chr(0xE720), MU_CHAR, YUN_CHAR, '桌呆', chr(CP)]
    for i, caption in enumerate(labels):
        x = 136 + i * 272
        label(draw, (x, 28), caption, 18)
        if i == 0:
            scan = Image.open(SCAN).convert('RGB')
            scan = scan.resize((round(scan.width * 242 / scan.height), 242))
            image.paste(scan, (x - scan.width // 2, 70))
        else:
            draw.text((x, 185), chars[i], font=faces[i], fill='#222', anchor='mm')
    image.save(FIGURES / 'result-comparison-e71e.png')
    small = Image.new('RGB', (1070, 330), '#f8f6f1')
    d = ImageDraw.Draw(small)
    d.text((25, 18), f'U+{CP:04X}：16 / 24 / 32 / 48 px，横排与竖排', font=label_font(22), fill='#222')
    font_bytes = production_bytes(glyph)
    text = '作' + chr(CP) + '。'
    for i, size in enumerate([16, 24, 32, 48]):
        f = ImageFont.truetype(BytesIO(font_bytes), size)
        x = 25 + i * 255
        d.text((x, 67), f'{size}px', font=label_font(18), fill='#555')
        d.text((x, 108), text, font=f, fill='#222')
        for j, c in enumerate(text):                      # the vertical column sits clear of the horizontal sample
            d.text((x + 190, 110 + j * size), c, font=f, fill='#222')
    small.save(FIGURES / 'small-text-context-e71e.png')
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><g transform="matrix(1 0 0 -1 0 870)">'
    svg += ''.join(f'<path d="{p["path"]}" fill="{p["color"]}"/>' for p in parts)
    (FIGURES / 'components-e71e.svg').write_text(svg + '</g></svg>\n')
    contour_figure(font0, parts, layout)


def contour_figure(font0, parts, layout):
    """㔽 with every contour numbered, and the glyph with its contours in the colours of its parts."""
    image = Image.new('RGB', (1160, 520), 'white')
    d = ImageDraw.Draw(image)
    S = 0.38
    recs = contours(font0, YUN_CHAR)
    result = []
    for i, p in enumerate(parts):
        if i == 0:
            src = pieces(font0)[0]
        else:
            src = take(contours(font0, p['source_char']), p['contours'])
        result.append(moved(src, Transform(*p['transform'])))
    for i, (title, rs, numbered) in enumerate(((f'㔽 U+{YUN_CP}：{len(recs)} 条轮廓', recs, True), (f'U+{CP:04X}：外框、小口两条、木', result, False))):
        x0, base = i * 580 + 50, 60 + 880 * S
        to_px = lambda pt: (x0 + pt[0] * S, base - pt[1] * S)
        label(d, (i * 580 + 290, 28), title, 18)
        for k, rec in enumerate(rs):
            _outline(d, rec, parts[k]['color'] if not numbered else COLORS[k % len(COLORS)], to_px, 3 if not numbered else 2)
            if numbered:
                bx = bbox(rec)
                cx, cy = x0 + (bx[0] + bx[2]) / 2 * S, base - (bx[1] + bx[3]) / 2 * S
                d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill='white', outline='black')
                d.text((cx, cy), str(k), font=label_font(15), fill='black', anchor='mm')
    m = layout['measured_on_木']
    label(d, (20, 480), f"㔽 取第 0 条（⺊连着外框，底边换成沿孔的绕行，缩到 {UPPER}）与第 2、3 条（小口）；木整字原宽、纵向 ×{layout['mu_scale'][1]}，竖顶接小口底边。",
           15, fill='#444', anchor='lm')
    image.save(FIGURES / 'contours-e71e.png')


def calibrate(font0, glyph, parts):
    """Record the scan metric's limits without changing production fonts: the composition against
    the woodblock, each part alone (the reserved slots E702 and E703 hold them in a scratch copy),
    the two donors and the two analogues."""
    from guji_pua_patch import chamfer, norm_ink
    frame, kou, mu, _facts = pieces(font0)
    units = {0xE702: glyph_of(font0, [frame, kou]), 0xE703: glyph_of(font0, [moved(mu, Transform(*parts[2]['transform']))])}
    face = ImageFont.truetype(BytesIO(scratch_with([(CP, glyph), (0xE702, units[0xE702]), (0xE703, units[0xE703])])), 220)
    mask = norm_ink(np.asarray(Image.open(MASK).convert('L')) < 128)
    rows = [('composition', chr(CP), face), ('frame-and-kou-only', chr(0xE702), face), ('mu-only', chr(0xE703), face),
            (f'{YUN_CHAR}-the-donor', YUN_CHAR, ImageFont.truetype(str(FONT0), 220)),
            (f'{MU_CHAR}-the-donor', MU_CHAR, ImageFont.truetype(str(FONT0), 220))]
    rows += [(f'{ch}-the-analogue', ch, ImageFont.truetype(str(FONT0), 220)) for ch, _ in ANALOGUES]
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
    'The scan score is a regression tripwire here, not a target: the glyph follows the small font, not the woodblock '
    '(user rule, 2026-11-26). The woodblock prints 卝 over a single 口 whose bottom is open, a 木 under it; the glyph takes '
    'the small font\'s 㔽 (⺊ over 回) with its bottom horizontal out and the inner 口 kept, and a 木 that meets the bottom '
    'line of that 口, as the user specified. The gate rejects a missing part (frame alone, 木 alone are recorded as controls).'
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
                          'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax], 'dist': dist,
                          'layout': layout, 'the_cut': facts['the_cut']}, ensure_ascii=False))
        if args.query:
            out = Path(args.query)
            out.mkdir(parents=True, exist_ok=True)
            path = out / 'rough-e71e.png'
            render_query(scratch_with([(CP, glyph)])).save(path)
            print('wrote', path)
        if args.preview:
            preview(font0, glyph, parts, layout)
        if args.calibrate:
            calibrate(font0, glyph, parts)


if __name__ == '__main__':
    main()
