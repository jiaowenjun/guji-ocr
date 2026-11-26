#!/usr/bin/env python3
"""Rebuild U+E71A ⿳⺊日上 and U+E71B ⿳⺊日𠀁 from complete small-font components.

Two forms the woodblock of @733 prints under 作 in the 𠧢 entry (「【韻寶】作X。
【說文長箋】作Y。X字原刻下从上。Y字原刻下从𠀁。」). The station and ctext print the
first as the headword 𠧢 itself and the second as 𡥣 (⿳⺊日子); the user rejected both
substitutions. Each form is the top and middle of 𡥣 (⺊ over 日) over the bottom of
another character: 上 as 𫵁 ⿱𫩠上 keeps it, and 𠀁 as 𤓳 ⿱爫𠀁 keeps it. All three
donors live in plane2; the targets go into plane0.

Which contours are taken is derived from each donor and asserted, never typed as an
index: the bottom of a stacked character is the one contour that holds the glyph's
lowest point, and the top and middle of 𡥣 are every other contour of it. A glyph is
refused when it does not end up with one contour per contour taken, with as many points
in each as the donor has.

The glyph follows the small font, not the woodblock (user rule, 2026-11-26). The top
and middle keep their native size and height. The bottom keeps its native size and is
centred on the axis of the middle; it keeps its height too when it fits under the
middle with the clearance 𡥣 keeps between 日 and 子, and its height is reduced to fit
that space when it does not (𠀁 is taller than the space), its base and width kept.
The whole is scaled to put the top on 848, centred in the em.

Default checks the frozen recipes without writing a font. --write-recipe writes the
authoring JSON; production insertion uses guji_pua_patch.py. --query DIR renders the
rough compositions to PNGs for the same-form search. --preview renders production bytes
or a scratch copy and draws the figures. --calibrate records scan-distance controls.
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

from guji_bu_jiong_wen_components import _hijack, label_font, scratch_bytes
from guji_ge_bi_components import _distance, _sample
from guji_songti_components import bbox, contours, moved

ROOT = Path(__file__).resolve().parents[2]
FONT0 = ROOT / 'guji-preview-grid/public/fonts/guji-plane0.ttf'
FONT2 = ROOT / 'guji-preview-grid/public/fonts/guji-plane2.ttf'
VERSION = 1          # the revision both slots were inserted with; SLOTS[cp]['version'] is the current one
EVIDENCE = ROOT / 'docs/research/evidence/e71a-e71b'
FIGURES = ROOT / 'docs/research/figures/e71a-e71b'
TOP_CHAR, TOP_CP, TOP_IDS = '𡥣', '21963', '⿳⺊日子'
SLOTS = {
    # Revision 2 of E71A (the user's choice, 2026-11-26): 上 is raised to sit against 日.
    0xE71A: {'ids': '⿳⺊日上', 'bottom_char': '𫵁', 'bottom_cp': '2BD41', 'part': '上', 'pressed': False, 'raised': True, 'version': 2},
    0xE71B: {'ids': '⿳⺊日𠀁', 'bottom_char': '𤓳', 'bottom_cp': '244F3', 'part': '𠀁', 'pressed': True, 'raised': False, 'version': 1},
}
AXIS = 512.0          # the middle's axis, and the whole glyph's, in the em
TOP = 848.0           # the anchor's top: an inserted glyph inherits the anchor's vmtx [1024, 22]
# The scan score is a regression tripwire. Calibrated 2026-11-26: the compositions score 3.348 and
# 3.593 against the woodblock, nearer than their donors; a glyph missing a part scores from 6.737.
GATE = 4.5
MIN_PART_GAP = 0.0
COLORS = ['#2563a6', '#d43a2f', '#2a9d4a', '#e08a00', '#7a3fb5', '#0f9c9c', '#c2187e', '#111111']
IDS_NOTE = (
    '本地 CHISE 快照（Basic 至 Ext-E）里没有任何字的 IDS 含 ⿳⺊日上 或 ⿳⺊日𠀁（也没有 ⺊日上、⺊日𠀁）。'
    '含 ⿳⺊日 的编码字里下部件都不是 上 或 𠀁：𠧫（下夊）、𠧻、𢂦（下巾）、𩐃（下韭）、U+315BB（下𡉀）、𡥣（下子）等；'
    '含 𠀁 的 45 个编码字没有一个上部是 ⺊日。IRG WS2024 对五个 IDS 查询均 Record Not Found。'
    '站方与 ctext 把第一个形写成字头 𠧢 本身、第二个写成下从子的 𡥣，而原文自己注明「字原刻下从上」「字原刻下从𠀁」；用户判定站方的顶替是错误的，不采纳。'
)


def suffix(cp):
    """'' for the first revision (its files are committed without one), '-v2' from the second on."""
    v = SLOTS[cp]['version']
    return '' if v == 1 else f'-v{v}'


def recipe_path(cp, version=None):
    """The frozen recipe of a slot at a revision: its current one unless one is given."""
    v = SLOTS[cp]['version'] if version is None else version
    return ROOT / f'tools/dataset/font-sources/{cp:04x}-songti-v{v}.json'


def asset(cp, kind):
    return ROOT / f'tools/dataset/font-sources/{cp:04x}-scan-{kind}.png'


def compiled_sha(font, ch):
    name = font.getBestCmap()[ord(ch)]
    return hashlib.sha256(font['glyf'][name].compile(font['glyf'])).hexdigest()


def verify_donors(font2, frozen=None):
    """(code point: hash) of the three donor glyphs as they are in the font. It also
    rebuilds every donor from its contours and refuses when the outline is not the one in
    the font: the pipeline that carries the contours into the new glyph is proven faithful.
    Only TrueType hinting is not carried (a recording pen does not hold it); no composed
    glyph of this series has any, and the donors keep theirs untouched."""
    if font2['head'].unitsPerEm != 1024:
        raise ValueError('Expected 1024-unit Songti fonts')
    hashes = {TOP_CP: compiled_sha(font2, TOP_CHAR)}
    hashes.update({s['bottom_cp']: compiled_sha(font2, s['bottom_char']) for s in SLOTS.values()})
    for ch in (TOP_CHAR,) + tuple(s['bottom_char'] for s in SLOTS.values()):
        recs = contours(font2, ch)
        pen = TTGlyphPen(None)
        for r in recs:
            r.replay(pen)
        glyph = pen.glyph()
        glyph.recalcBounds(font2['glyf'])
        stored = copy.deepcopy(font2['glyf'][font2.getBestCmap()[ord(ch)]])
        stored.program.fromBytecode([])
        if glyph.compile(font2['glyf']) != stored.compile(font2['glyf']):
            raise ValueError(f'{ch} does not rebuild from its contours: the outline differs')
    if frozen is not None and hashes != frozen:
        raise ValueError('A donor changed since the recipes were frozen; review the source contours')
    return hashes


def lowest_contour(recs):
    """The one contour that holds the glyph's lowest point, with every contour's box."""
    boxes = [bbox(r) for r in recs]
    low = min(b[1] for b in boxes)
    hits = [i for i, b in enumerate(boxes) if b[1] == low]
    if len(hits) != 1:
        raise ValueError(f'The lowest point is shared by contours {hits}; the bottom would be ambiguous')
    return hits[0], boxes


def take(recs, indices):
    pen = RecordingPen()
    for i in indices:
        recs[i].replay(pen)
    return pen


def pieces(font2, cp):
    """(top and middle, bottom, the top donor's own bottom, facts). The top and middle are
    every contour of 𡥣 but the one holding its lowest point (子); the bottom is the one
    contour of the bottom donor that holds its lowest point."""
    slot = SLOTS[cp]
    recs = contours(font2, TOP_CHAR)
    sub, boxes = lowest_contour(recs)
    top = [i for i in range(len(recs)) if i != sub]
    high = max(i for i, b in enumerate(boxes) if b[3] == max(x[3] for x in boxes))
    if high not in top or len(top) != len(recs) - 1:
        raise ValueError('The top of 𡥣 is not among the contours taken for the top and middle')
    brecs = contours(font2, slot['bottom_char'])
    bottom, bboxes = lowest_contour(brecs)
    left, right = min(b[0] for b in bboxes), max(b[2] for b in bboxes)
    if bboxes[bottom][2] - bboxes[bottom][0] < 0.8 * (right - left):
        raise ValueError(f"The lowest contour of {slot['bottom_char']} is not a full-width base stroke")
    facts = {
        'top_donor': {'char': TOP_CHAR, 'cp': f'U+{TOP_CP}', 'ids': TOP_IDS, 'contours': len(recs),
                      'boxes': [[round(v, 1) for v in b] for b in boxes],
                      'its_own_bottom': {'contour': sub, 'part': '子', 'box': [round(v, 1) for v in boxes[sub]]},
                      'taken_top_and_middle': top},
        'bottom_donor': {'char': slot['bottom_char'], 'cp': f"U+{slot['bottom_cp']}", 'contours': len(brecs),
                         'boxes': [[round(v, 1) for v in b] for b in bboxes], 'taken_bottom': [bottom], 'part': slot['part']},
    }
    return take(recs, top), take(brecs, [bottom]), take(recs, [sub]), facts


def placement(top, bottom, own_bottom, pressed, raised=False):
    """(affine of the top and middle, affine of the bottom, facts): native donor coordinates
    into the glyph's coordinates.

    Across: both parts centred on the middle's axis. Down the em: the top and middle keep
    their height. The bottom keeps its height when it fits under the middle with the
    clearance 𡥣 keeps between 日 and 子; otherwise (pressed) its height is reduced to fit
    that space, its base staying where it is and its width kept. When raised, the bottom is
    moved up instead, at its own size, until its top edge is where the top of 子 is in 𡥣:
    as close to 日 as the donor keeps its own bottom, its base rising with it. The whole is
    then scaled to put the top on 848 and centred in the em."""
    if pressed and raised:
        raise ValueError('A bottom cannot be pressed and raised at once')
    tb, bb, db = bbox(top), bbox(bottom), bbox(own_bottom)
    own_gap = tb[1] - db[3]                    # between 日 and 子 in 𡥣
    top_part = Transform(1, 0, 0, 1, AXIS - (tb[0] + tb[2]) / 2, 0)
    press, sy = Transform(), None
    if pressed and bb[3] > tb[1] - own_gap:
        sy = (tb[1] - own_gap - bb[1]) / (bb[3] - bb[1])
        press = Transform(1, 0, 0, sy, 0, bb[1] * (1 - sy))
    pressed_box = bbox(moved(bottom, press))
    lift = 0.0
    if raised:
        lift = (tb[1] - own_gap) - pressed_box[3]      # up to where the top of 子 is in 𡥣
        if lift <= 0:
            raise ValueError(f'Nothing to raise: the bottom already reaches {pressed_box[3]}')
    bottom_part = Transform(1, 0, 0, 1, AXIS - (pressed_box[0] + pressed_box[2]) / 2, lift).transform(press)
    t, b = moved(top, top_part), moved(bottom, bottom_part)
    gap = _distance(t, b)
    tb, bb = bbox(t), bbox(b)
    box = (min(tb[0], bb[0]), min(tb[1], bb[1]), max(tb[2], bb[2]), max(tb[3], bb[3]))
    if box[0] < 0 or box[2] > 1024:
        raise ValueError(f'The composition is wider than the em: {box}')
    scale = TOP / box[3]
    whole = Transform(scale, 0, 0, scale, AXIS - scale * (box[0] + box[2]) / 2, TOP - scale * box[3])
    facts = {'clearance_the_top_donor_keeps': round(own_gap, 2),
             'bottom_height_kept': sy is None, 'bottom_height_scale': None if sy is None else round(sy, 4),
             'gap_between_parts_before_scaling': round(gap, 2),
             'bottom_shift_native_units': [round(bottom_part.dx, 2), round(bottom_part.dy, 2)],
             'common': [round(scale, 4)], 'box_before_scaling': [round(v, 2) for v in box]}
    if raised:                      # only from the second revision on, so that a first-revision recipe still reproduces
        facts['bottom_raised_by'] = round(lift, 2)
        facts['raised'] = True
    return whole.transform(top_part), whole.transform(bottom_part), facts


def contour_counts(recs, indices, transform):
    """On-curve points per contour when a taken contour is built alone, the way the glyph is built."""
    counts = []
    for i in indices:
        pen = TTGlyphPen(None)
        moved(recs[i], transform).replay(pen)
        counts.append(len(pen.glyph().coordinates))
    return counts


def build(font0, font2, cp):
    """The glyph, its parts as recipe components, the inventory facts and the layout facts."""
    slot = SLOTS[cp]
    top, bottom, own_bottom, facts = pieces(font2, cp)
    top_tf, bottom_tf, layout = placement(top, bottom, own_bottom, slot['pressed'], slot.get('raised', False))
    plan = [
        (TOP_CHAR, facts['top_donor']['taken_top_and_middle'], top, top_tf,
         '上部与中部（𡥣的⺊与日：⺊连着日的框是一条轮廓，日内另有两条）', COLORS[0]),
        (slot['bottom_char'], facts['bottom_donor']['taken_bottom'], bottom, bottom_tf,
         f"下部（{slot['bottom_char']}的{slot['part']}）", COLORS[1]),
    ]
    parts, pen = [], TTGlyphPen(None)
    for char, indices, source, transform, role, color in plan:
        if transform.xx * transform.yy - transform.xy * transform.yx <= 0:
            raise ValueError('Reflected source component')
        result = moved(source, transform)
        result.replay(pen)
        src, dst = SVGPathPen(None), SVGPathPen(None)
        source.replay(src)
        result.replay(dst)
        parts.append({'source_char': char, 'codepoint': f'U+{ord(char):X}', 'source_font': 'guji-plane2.ttf',
                      'contours': list(indices), 'role': role, 'color': color,
                      'source_bounds': list(bbox(source)), 'bounds': list(bbox(result)), 'transform': list(transform),
                      'extraction': 'complete contours; one positive affine per component; no trimming, mirroring, redrawing or union',
                      'source_path': src.getCommands(), 'path': dst.getCommands()})
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    taken = [i for p in parts for i in p['contours']]
    ends = list(glyph.endPtsOfContours)
    counts = [ends[0] + 1] + [ends[i] - ends[i - 1] for i in range(1, len(ends))]
    alone = [n for p, (char, indices, _s, _t, _r, _c) in zip(parts, plan) for n in contour_counts(contours(font2, char), indices, Transform(*p['transform']))]
    if glyph.numberOfContours != len(taken) or counts != alone:
        raise ValueError(f'{len(taken)} contours were taken and the glyph has {glyph.numberOfContours}; points per contour {counts} against {alone}')
    if abs(glyph.yMax - TOP) > 0.5 or glyph.xMin < 0 or glyph.xMax > 1024:
        raise ValueError('yMax must stay 848 to inherit the anchor vertical origin; the glyph must sit in the em')
    frame, lower = parts
    gap = _distance(moved(take(contours(font2, frame['source_char']), frame['contours']), Transform(*frame['transform'])),
                    moved(take(contours(font2, lower['source_char']), lower['contours']), Transform(*lower['transform'])))
    if gap < MIN_PART_GAP:
        raise ValueError(f'The parts overlap: {gap:.2f}')
    return glyph, parts, facts, layout, round(gap, 2)


def make_recipe(font0, font2, cp, donor_hashes):
    slot = SLOTS[cp]
    glyph, parts, facts, layout, gap = build(font0, font2, cp)
    return {
        'schema': 2, 'scheme': 'compose',
        'construction': f"top-and-middle-of-u{TOP_CP.lower()}-over-{slot['part']}-of-u{slot['bottom_cp'].lower()}",
        'revision': slot['version'],
        'description': (f"U+{cp:04X}：康熙 @733 𠧢条「【韻寶】作X。【說文長箋】作Y。X字原刻下从上。Y字原刻下从𠀁。」里的{slot['ids']}，"
                        f"𡥣的⺊与日之下是{slot['bottom_char']}的{slot['part']}；仅小字，完整构形不得用 𠧢 或 𡥣 代替。"),
        'units_per_em': 1024, 'font': 'guji-plane0.ttf',
        'generator': 'tools/dataset/guji_bu_ri_stack_components.py',
        'scan_source': str(asset(cp, 'original').relative_to(ROOT)),
        'descriptive_ids': slot['ids'],
        'unicode_status': 'independent-codepoint-not-confirmed',
        'unicode_note': IDS_NOTE,
        'donor_glyph_sha256': {},
        'external_donors': [{
            'font': 'guji-preview-grid/public/fonts/guji-plane2.ttf',
            'font_sha256': hashlib.sha256(FONT2.read_bytes()).hexdigest(),
            'glyph_sha256': dict(donor_hashes),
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
            'max_chamfer': slot.get('gate', GATE), 'min_component_gap_units': MIN_PART_GAP,
            'measured_min_component_distance_units': gap,
            'taken': {'top_and_middle_of_𡥣': facts['top_donor']['taken_top_and_middle'],
                      f"bottom_of_{slot['bottom_char']}": facts['bottom_donor']['taken_bottom']},
            'layout': layout,
            'note': ('One contour in the glyph for every contour taken, with as many points as the donor has. '
                     'Both parts at native size. The top and middle at their own height; the bottom centred on the axis of the middle, '
                     + ('at its own height.' if layout['bottom_height_kept'] else f"its height scaled to {layout['bottom_height_scale']} to fit the space under the middle, base and width kept.")
                     + (f" Raised by {layout['bottom_raised_by']} native units so that its top edge sits where the top of 子 is in 𡥣 (revision 2)." if layout.get('raised') else '')
                     + f" The scan score is a regression tripwire, not a target (see chamfer-calibration{suffix(cp)}.json)."),
        },
        'note': (f"Two complete native components: the top and middle are every contour of 𡥣 but 子, the bottom is the one contour of {slot['bottom_char']} "
                 f"that holds its lowest point ({slot['part']}). The whole is scaled to put the top on 848."),
    }


# --- views -------------------------------------------------------------------------------------------------

def production_bytes(cp, glyph):
    """The font as it is in production when it already holds this glyph, else a scratch copy."""
    with TTFont(FONT0, recalcTimestamp=False) as font:
        name = font.getBestCmap().get(cp)
        if name is not None and font['glyf'][name].compile(font['glyf']) == glyph.compile(font['glyf']):
            return FONT0.read_bytes()
    return scratch_bytes(cp, glyph)


def render_query(font_bytes, cp):
    image = Image.new('L', (440, 440), 255)
    ImageDraw.Draw(image).text((44, 44), chr(cp), font=ImageFont.truetype(BytesIO(font_bytes), 220), fill=0)
    return image


def _outline(draw, rec, color, to_px, width=3):
    points, edges = _sample(rec)
    for s, e in edges:
        draw.line([to_px(s), to_px(e)], fill=color, width=width)


def contour_figure(font0, font2, cp, glyph, parts):
    """Every contour of the donors, numbered, and of the glyph, in its own colour."""
    _, _, _, facts = pieces(font2, cp)
    image = Image.new('RGB', (1720, 480), 'white')
    d = ImageDraw.Draw(image)
    S = 0.36
    panels = [(f'𡥣 U+{TOP_CP}：{facts["top_donor"]["contours"]} 条轮廓', contours(font2, TOP_CHAR), Transform(), True),
              (f"{SLOTS[cp]['bottom_char']} U+{SLOTS[cp]['bottom_cp']}：{facts['bottom_donor']['contours']} 条轮廓",
               contours(font2, SLOTS[cp]['bottom_char']), Transform(), True),
              (f'U+{cp:04X}：上中部 3 条、下部 1 条',
               [moved(take(contours(font2, p['source_char']), p['contours']), Transform(*p['transform'])) for p in parts], Transform(), False)]
    for i, (title, recs, _tf, numbered) in enumerate(panels):
        x0, base = i * 570 + 40, 60 + 870 * S
        to_px = lambda p: (x0 + p[0] * S, base - p[1] * S)
        d.text((i * 570 + 285, 28), title, font=label_font(18), fill='#222', anchor='mm')
        for k, rec in enumerate(recs):
            _outline(d, rec, parts[k]['color'] if i == 2 else COLORS[k % len(COLORS)], to_px)
            if numbered:
                b = bbox(rec)
                cx, cy = x0 + (b[0] + b[2]) / 2 * S, base - (b[1] + b[3]) / 2 * S
                d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill='white', outline='black')
                d.text((cx, cy), str(k), font=label_font(15), fill='black', anchor='mm')
    taken_top, taken_bottom = facts['top_donor']['taken_top_and_middle'], facts['bottom_donor']['taken_bottom']
    d.text((20, 458), f"𡥣 取 {taken_top}（⺊日），子（第 {facts['top_donor']['its_own_bottom']['contour']} 条）不取；{SLOTS[cp]['bottom_char']} 取第 {taken_bottom[0]} 条（{SLOTS[cp]['part']}）。",
           font=label_font(17), fill='#444')
    image.save(FIGURES / f'contours-{cp:04x}{suffix(cp)}.png')


def preview(font0, font2, cp, glyph, parts):
    FIGURES.mkdir(parents=True, exist_ok=True)
    slot = SLOTS[cp]
    font_bytes = production_bytes(cp, glyph)
    face = ImageFont.truetype(BytesIO(font_bytes), 212)
    donor_face = ImageFont.truetype(str(FONT2), 212)
    image = Image.new('RGB', (1080, 340), '#f8f6f1')
    draw = ImageDraw.Draw(image)
    for i, label in enumerate(['733 页原刻', '𡥣（取上、中部）', f"{slot['bottom_char']}（取下部）", f'组合 U+{cp:04X}']):
        draw.text((135 + i * 270, 28), label, font=label_font(19), fill='#222', anchor='mm')
    scan = Image.open(asset(cp, 'original')).convert('RGB')
    scan = scan.resize((round(scan.width * 242 / scan.height), 242))
    image.paste(scan, (14 + (242 - scan.width) // 2, 70))
    draw.text((405, 185), TOP_CHAR, font=donor_face, fill='#222', anchor='mm')
    draw.text((675, 185), slot['bottom_char'], font=donor_face, fill='#222', anchor='mm')
    draw.text((945, 185), chr(cp), font=face, fill='#222', anchor='mm')
    image.save(FIGURES / f'result-comparison-{cp:04x}{suffix(cp)}.png')
    small = Image.new('RGB', (1070, 330), '#f8f6f1')
    d = ImageDraw.Draw(small)
    d.text((25, 18), f'U+{cp:04X}{"（v" + str(slot["version"]) + "）" if slot["version"] > 1 else ""}：16 / 24 / 32 / 48 px，横排与竖排', font=label_font(22), fill='#222')
    text = '作' + chr(cp) + '。'
    for i, size in enumerate([16, 24, 32, 48]):
        f = ImageFont.truetype(BytesIO(font_bytes), size)
        x = 25 + i * 255
        d.text((x, 67), f'{size}px', font=label_font(18), fill='#555')
        d.text((x, 108), text, font=f, fill='#222')
        for j, c in enumerate(text):                      # the vertical column sits clear of the horizontal sample
            d.text((x + 190, 110 + j * size), c, font=f, fill='#222')
    small.save(FIGURES / f'small-text-context-{cp:04x}{suffix(cp)}.png')
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><g transform="matrix(1 0 0 -1 0 870)">'
    svg += ''.join(f'<path d="{p["path"]}" fill="{p["color"]}"/>' for p in parts)
    (FIGURES / f'components-{cp:04x}{suffix(cp)}.svg').write_text(svg + '</g></svg>\n')
    contour_figure(font0, font2, cp, glyph, parts)
    if slot['version'] > 1:
        revision_figure(font0, font2, cp, font_bytes, slot)


def revision_figure(font0, font2, cp, font_bytes, slot):
    """For a slot past its first revision: the previous revision beside the current one, at a
    size where every stroke can be seen, and at app sizes. The previous one is rebuilt with
    the first revision's rule (not raised, not pressed), nothing is read from the font."""
    top, bottom, own_bottom, _ = pieces(font2, cp)
    top_tf, bottom_tf, _ = placement(top, bottom, own_bottom, False, False)
    v1 = scratch_bytes(cp, _glyph_of([(top, top_tf), (bottom, bottom_tf)], font0))
    big, old = ImageFont.truetype(BytesIO(font_bytes), 212), ImageFont.truetype(BytesIO(v1), 212)
    image = Image.new('RGB', (760, 620), '#f8f6f1')
    d = ImageDraw.Draw(image)
    for i, label in enumerate(['v1（原高度）', f'v{slot["version"]}（下部抬高贴近中部）']):
        d.text((190 + i * 380, 28), label, font=label_font(19), fill='#222', anchor='mm')
    d.text((190, 210), chr(cp), font=old, fill='#222', anchor='mm')
    d.text((570, 210), chr(cp), font=big, fill='#222', anchor='mm')
    d.text((25, 388), '同一串字，v1 与 v2：16 / 24 / 32 / 48 px（上行 v1，下行 v2）', font=label_font(19), fill='#222')
    for col, size in enumerate([16, 24, 32, 48]):
        x = 40 + col * 180
        d.text((x, 420), f'{size}px', font=label_font(16), fill='#555')
        d.text((x, 445), '作' + chr(cp) + '。', font=ImageFont.truetype(BytesIO(v1), size), fill='#222')
        d.text((x, 460 + size + 22), '作' + chr(cp) + '。', font=ImageFont.truetype(BytesIO(font_bytes), size), fill='#222')
    image.save(FIGURES / f'revision-v1-v{slot["version"]}-{cp:04x}.png')


def _glyph_of(pairs, font0):
    pen = TTGlyphPen(None)
    for rec, transform in pairs:
        moved(rec, transform).replay(pen)
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    return glyph


def scratch_with(items):
    """A scratch copy of plane0 with each (code point, glyph) of items in place, as bytes."""
    with TTFont(FONT0, recalcTimestamp=False) as scratch:
        for code, item in items:
            _hijack(scratch, code, item)
        blob = BytesIO()
        scratch.save(blob)
    return blob.getvalue()


def _alone(rec, transform, font0):
    pen = TTGlyphPen(None)
    moved(rec, transform).replay(pen)
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    return glyph


def calibrate_slots(font0, font2, glyphs):
    """Record the scan metric's limits without changing production fonts: each composition
    against the woodblock, next to its own halves alone (the reserved slots E702 and E703
    hold them in a scratch copy), the donors and the other slot."""
    import numpy as np
    from guji_pua_patch import chamfer, norm_ink
    donor_face = ImageFont.truetype(str(FONT2), 220)
    faces = {}
    if len(glyphs) < len(SLOTS):               # --only: the other slot is still needed as a control
        glyphs = {c: build(font0, font2, c)[0] for c in SLOTS}
    for cp, glyph in glyphs.items():
        top, bottom, own_bottom, _ = pieces(font2, cp)
        top_tf, bottom_tf, _ = placement(top, bottom, own_bottom, SLOTS[cp]['pressed'], SLOTS[cp].get('raised', False))
        faces[cp] = ImageFont.truetype(BytesIO(scratch_with([
            (cp, glyph), (0xE702, _alone(top, top_tf, font0)), (0xE703, _alone(bottom, bottom_tf, font0))])), 220)
    scores = {}
    calibrated = [cp for cp in glyphs if SLOTS[cp]['version'] > 1] or list(SLOTS)
    for cp in calibrated:
        other = [c for c in SLOTS if c != cp][0]
        mask = norm_ink(np.asarray(Image.open(asset(cp, 'mask')).convert('L')) < 128)
        rows = [(f'composition-U+{cp:04X}', chr(cp), faces[cp]), ('top-and-middle-only', chr(0xE702), faces[cp]),
                ('bottom-only', chr(0xE703), faces[cp]), (f'{TOP_CHAR}-top-donor', TOP_CHAR, donor_face),
                (f"{SLOTS[cp]['bottom_char']}-bottom-donor", SLOTS[cp]['bottom_char'], donor_face),
                (f'the-other-slot-U+{other:04X}', chr(other), faces[other])]
        for label, ch, f in rows:
            image = Image.new('L', (440, 440), 255)
            ImageDraw.Draw(image).text((44, 44), ch, font=f, fill=0)
            scores.setdefault(f'U+{cp:04X}', {})[label] = float(chamfer(norm_ink(np.asarray(image) < 128), mask))
    later = any(SLOTS[cp]['version'] > 1 for cp in calibrated)      # a later revision gets its own file
    output = EVIDENCE / ('chamfer-calibration' + ('-v2' if later else '') + '.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'method': 'norm_ink128 and PIL220 at (44,44), matching the patcher; scratch copies in memory only',
        'gate': {f'U+{cp:04X}': SLOTS[cp].get('gate', GATE) for cp in calibrated}, 'scores': {k: {a: round(b, 3) for a, b in v.items()} for k, v in scores.items()},
        'decision': DECISION + (DECISION_LATER if later else ''),
    }, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: {a: round(b, 3) for a, b in v.items()} for k, v in scores.items()}, ensure_ascii=False))


DECISION = (
    'The scan score is a regression tripwire here, not a target: the glyph follows the small font, '
    'not the woodblock (user rule, 2026-11-26). The woodblock stacks the three parts in a tall, narrow '
    'cell; the font keeps the top and middle of 𡥣 at their own size and height and gives the bottom '
    'the space under 日. The gate rejects a missing part (top-only and bottom-only are recorded as controls).'
)
DECISION_LATER = (
    ' Revision 2 of E71A (the user\'s choice, 2026-11-26) raises the 上 at its own size until its top edge is where '
    'the top of 子 is in 𡥣; the bottom-only control is the raised 上 alone. The gate is not relaxed for it.'
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write-recipe', action='store_true')
    parser.add_argument('--query', help='write the rough compositions to this directory as sweep queries')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--calibrate', action='store_true')
    parser.add_argument('--only', help='restrict --query / --preview / --calibrate to this slot, as E71A')
    args = parser.parse_args()
    if args.only:
        args.only = int(args.only, 16)
        if args.only not in SLOTS:
            raise SystemExit('--only takes E71A or E71B')
    with TTFont(FONT0, recalcTimestamp=False) as font0, TTFont(FONT2, recalcTimestamp=False) as font2:
        hashes = verify_donors(font2)
        glyphs = {}
        for cp in [c for c in SLOTS if not args.only or c == args.only]:
            glyphs[cp] = build(font0, font2, cp)[0]
            path = recipe_path(cp)
            if args.write_recipe:
                path.write_text(json.dumps(make_recipe(font0, font2, cp, hashes), ensure_ascii=False, indent=2) + '\n')
            elif path.exists():
                if json.loads(path.read_text()) != make_recipe(font0, font2, cp, hashes):
                    raise SystemExit(f'Rebuilt recipe differs from frozen data: {path.name}')
            else:
                print(f'No frozen recipe at {path.name} yet; this is the rough composition')
            glyph, parts, facts, layout, gap = build(font0, font2, cp)
            print(json.dumps({'cp': f'U+{cp:04X}', 'digest': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(),
                              'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                              'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax],
                              'taken': [p['contours'] for p in parts], 'part_bounds': [[round(v, 1) for v in p['bounds']] for p in parts],
                              'gap': gap, 'layout': layout}, ensure_ascii=False))
            if args.query:
                out = Path(args.query)
                out.mkdir(parents=True, exist_ok=True)
                path = out / f'rough-{cp:04x}{suffix(cp)}.png'
                render_query(scratch_bytes(cp, glyphs[cp]), cp).save(path)
                print('wrote', path)
            if args.preview:
                preview(font0, font2, cp, glyph, parts)
        if args.calibrate:
            calibrate_slots(font0, font2, glyphs)


if __name__ == '__main__':
    main()
