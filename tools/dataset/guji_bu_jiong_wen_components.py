#!/usr/bin/env python3
"""Rebuild U+E719 ⿵⿱⺊冂文 from complete small-font components.

Revision 2 (2026-11-26). v1 drew the 文 inside the enclosure without its dot. 閔 keeps
the 文 as two contours between the halves of the 門: the bar with the crossing strokes
(c2) and, above it, the dot (c7). v1 took c2 alone and described it as the whole 文; the
user reported the missing dot from the app. v2 takes both contours. Across, the 文 is
still centred in the cavity. Vertically, centring the taller box would send the right
leg of the 文 to within 10.4 units of the foot of the enclosure's right wall, so the 文
now stands where its dot is as far below the top bar as its right leg is above that
foot (about 44 units each), solved on the exact outlines. The set of contours that lie
inside the 門 is derived from the donor and checked, so a part of the 文 cannot be
dropped by a hand-picked index again.

Default checks the frozen recipe without writing a font. --write-recipe writes
the authoring JSON; production insertion uses guji_pua_patch.py. --query renders the
composition to a PNG for the same-form search. --preview renders production bytes
after insertion or an in-memory diagnostic font before it. --calibrate records
scan-distance controls. None of these writes a font.

Enclosure composition with one external and one internal donor. The station
paragraph and ctext print the form as its encoded neighbour 𠧜 (「亦作𠧜」, though
the next sentence says the character takes 文, not 女); the user rejected that
substitution. The woodblock of @732 prints one glyph the size of a small
character, under 亦作 in the 𠧜 entry.

The glyph follows the small font, not the woodblock: both parts keep their
native size. The enclosure is 𠧜's own outline (⿱⺊冂, one contour). The 文 is
the one inside 閔 ⿵門文, placed in the middle of the enclosure's cavity, where
𠧜 keeps its 女; at native size it fills the cavity the way the woodblock's 文
does (four fifths of its width), so nothing is scaled but the whole.
"""
import argparse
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

from guji_ge_bi_components import _crossings, _distance, _sample
from guji_songti_components import bbox, contours, moved

ROOT = Path(__file__).resolve().parents[2]
FONT0 = ROOT / 'guji-preview-grid/public/fonts/guji-plane0.ttf'
FONT2 = ROOT / 'guji-preview-grid/public/fonts/guji-plane2.ttf'
VERSION = 2
RECIPES = {1: ROOT / 'tools/dataset/font-sources/e719-songti-v1.json',
           2: ROOT / 'tools/dataset/font-sources/e719-songti-v2.json'}
RECIPE = RECIPES[VERSION]
SCAN = ROOT / 'tools/dataset/font-sources/e719-scan-original.png'
MASK = ROOT / 'tools/dataset/font-sources/e719-scan-mask.png'
FIGURES = ROOT / 'docs/research/figures/e719'
CP = 0xE719
# 閔 lives in the target font; 𠧜 is one plane up in the same family.
DONOR_INTERNAL = {'9594': 'fdac460f26c6ef65c3fba4a778c4ca41efdecd36811ac8451049253029f52b8d'}
DONOR_EXTERNAL = {'209DC': 'ae4d508230b7d2d379b2dbdfcdc951999ba711f3c7532a92abb42bed16cff58b'}
# 閔 has eight contours: c0 and c1 are the two halves of the 門 and c3-c6 its counters.
# Inside sit c2 (the bar and the crossing strokes of 文) and c7 (the dot above the bar).
# v1 took (2,) and so drew the 文 without its dot. inner_contours() derives this set
# from the donor and pieces() refuses to build when the two disagree.
WEN_CONTOURS, ENCLOSURE_CONTOURS = (2, 7), (0,)
# A vertical query line through the top bar, left of the stroke that rises above it.
BAR_PROBE_X = 300.0
# The anchor's top: the inserted glyph inherits the anchor's vmtx [1024, 22].
TOP = 848.0
# The 文 stays at least this far from the enclosure everywhere; the series' floor.
MIN_PART_GAP = 16.0
GATE = 5.5
REVISION_NOTE = (
    'v2：补上文的点。閔门内的文是两条轮廓——第 2 条（横与交叉两笔）和第 7 条（横上方的点）；v1 只取了第 2 条，'
    '框内的文没有点，用户在应用里指出（2026-11-26）。v2 两条都取。横向仍居中入腔；纵向若按加高后的外框居中，'
    '文的右腿会伸到外围右墙墙脚以内 10.4 个单位（不过 16 的闸），所以改为「点离上横、右腿离墙脚等距」'
    '（各约 44 个单位，用精确轮廓距离解出，见 vertical_shift）。'
    '门内轮廓的集合改为从供体推导并断言，见 inner_contours()。'
)
DECISION = (
    'The scan score is a regression tripwire here, not a target: the glyph follows the small font, '
    'not the woodblock (user rule, 2026-11-26). The woodblock draws the enclosure tall and narrow '
    '(its cavity about 46 by 60 px) around a nearly square 文; the font draws the enclosure as in 𠧜 '
    '(cavity about 703 by 657 units) and keeps the 文 that 閔 holds (578 by 499 with its dot), standing '
    'where its dot is as far below the top bar as its right leg is above the foot of the right wall. With both '
    'parts at native size the residual is expected, and 𠧜 (the same enclosure over 女) as well as the '
    'standalone 文 score closer to the scan than the composition does. The gate rejects a missing half '
    '(enclosure-only 10.278, 文-only 6.569 in v1); identity rests on the transcription the user gave '
    '(⿵⿱⺊冂文; the station\'s 𠧜 is rejected), the woodblock cell under 亦作 and the complete-component '
    'provenance. v1, the same glyph without the dot, is kept as a control: the dot is a small part of '
    'the ink, so the scan score barely tells the two apart; it is checked structurally instead '
    '(inner_contours() and the contour count), not by this score.'
)


def verify_donors(font0, font2):
    for font, hashes in ((font0, DONOR_INTERNAL), (font2, DONOR_EXTERNAL)):
        if font['head'].unitsPerEm != 1024:
            raise ValueError('Expected 1024-unit Songti fonts')
        cmap = font.getBestCmap()
        for cp, expected in hashes.items():
            name = cmap[int(cp, 16)]
            if hashlib.sha256(font['glyf'][name].compile(font['glyf'])).hexdigest() != expected:
                raise ValueError(f'Donor U+{cp} changed; review the source contours')


def inner_contours(font0):
    """(indices, facts) of every contour of 閔 that lies inside the 門: those whose
    horizontal centre falls between the facing edges of its two halves. The halves are
    the two tallest contours of the glyph."""
    outlines = contours(font0, '閔')
    boxes = [bbox(o) for o in outlines]
    tallest = sorted(range(len(outlines)), key=lambda i: boxes[i][3] - boxes[i][1], reverse=True)[:2]
    left = min(tallest, key=lambda i: boxes[i][0])
    right = max(tallest, key=lambda i: boxes[i][0])
    facing = (boxes[left][2], boxes[right][0])
    inner = tuple(i for i, b in enumerate(boxes) if facing[0] < (b[0] + b[2]) / 2 < facing[1])
    facts = {
        'contours': [{'index': i, 'bounds': list(b)} for i, b in enumerate(boxes)],
        'halves_of_門': sorted(tallest), 'facing_edges_x': [round(v, 2) for v in facing],
        'inside_the_門': list(inner),
        'reading': 'c2: the bar and the crossing strokes of 文; c7: the dot above the bar; c3-c6: counters of the 門',
        'v1_took': [2],
    }
    return inner, facts


def enclosure_piece(font2):
    outlines = contours(font2, '𠧜')
    if len(outlines) != 3:
        raise ValueError('Donor contour inventory changed')
    enclosure = RecordingPen()
    for i in ENCLOSURE_CONTOURS:
        outlines[i].replay(enclosure)
    return enclosure


def wen_piece(font0, indices):
    outlines = contours(font0, '閔')
    if len(outlines) != 8:
        raise ValueError('Donor contour inventory changed')
    wen = RecordingPen()
    for i in indices:
        outlines[i].replay(wen)
    return wen


def pieces(font0, font2):
    """(enclosure, 文, body of the 文, dot of the 文, facts), native recordings. The body is
    the largest contour inside the 門, the dot every other one."""
    inner, facts = inner_contours(font0)
    if inner != WEN_CONTOURS:
        raise ValueError(f'The 文 inside 閔 is contours {inner}, not {WEN_CONTOURS}; a part of it would be missing')
    outlines = contours(font0, '閔')
    boxes = {i: bbox(outlines[i]) for i in inner}
    biggest = max(inner, key=lambda i: (boxes[i][2] - boxes[i][0]) * (boxes[i][3] - boxes[i][1]))
    body, dot = tuple(i for i in inner if i == biggest), tuple(i for i in inner if i != biggest)
    return enclosure_piece(font2), wen_piece(font0, WEN_CONTOURS), wen_piece(font0, body), wen_piece(font0, dot), facts


def cavity(enclosure):
    """(left, bottom, right, top) of the enclosure's inner walls, read from its own
    outline: the lower edge of the top bar, then the two inner faces of the side
    walls on a line halfway between that edge and the walls' lower end."""
    points, edges = _sample(enclosure)
    bottom = float(points[:, 1].min())
    top = float(np.sort(_crossings(edges[:, :, ::-1], BAR_PROBE_X))[0])
    walls = np.sort(_crossings(edges, (top + bottom) / 2))
    if len(walls) != 4:
        raise ValueError(f'Expected two side walls on the probe line, got {walls}')
    return float(walls[1]), bottom, float(walls[2]), top


def common_affine(enclosure):
    """The whole scaled tall as 848/859 and centred in the em."""
    b = bbox(enclosure)
    scale = TOP / b[3]
    return Transform(scale, 0, 0, scale, 512 - scale * (b[0] + b[2]) / 2, TOP - scale * b[3])


def placement_v1(enclosure, wen):
    """v1's rule, kept so the frozen v1 glyph can be rebuilt: the 文's box centred in the cavity."""
    left, bottom, right, top = cavity(enclosure)
    a = bbox(wen)
    shift = Transform(1, 0, 0, 1, (left + right) / 2 - (a[0] + a[2]) / 2, (top + bottom) / 2 - (a[1] + a[3]) / 2)
    whole = common_affine(enclosure)
    return whole, whole.transform(shift), (left, bottom, right, top)


def vertical_shift(enclosure, body, dot, dx):
    """(dy, gap of the dot, gap of the body), native units: the vertical shift at which the
    dot and the body are equally far from the enclosure, the 文 already moved across by dx.
    The dot approaches the top bar as the 文 rises; the body's right leg approaches the foot
    of the right wall as it sinks. That foot is a slanted tip, so dx changes its distance
    and has to be in place while dy is solved."""
    def gaps(dy):
        move = Transform(1, 0, 0, 1, dx, dy)
        return _distance(moved(dot, move), enclosure), _distance(moved(body, move), enclosure)
    lo, hi = -80.0, 80.0
    if not gaps(lo)[0] > gaps(lo)[1] or not gaps(hi)[0] < gaps(hi)[1]:
        raise ValueError('The balanced position is not bracketed; review the outlines')
    for _ in range(50):
        mid = (lo + hi) / 2
        g_dot, g_body = gaps(mid)
        if g_dot > g_body:
            lo = mid
        else:
            hi = mid
    dy = (lo + hi) / 2
    g_dot, g_body = gaps(dy)
    return dy, g_dot, g_body


def placement(enclosure, wen, body, dot):
    """(common affine, the 文's shift in native units, the cavity, (dy, gap of the dot, gap of
    the body)). Both parts keep their size. Across, the 文's box is centred in the cavity.
    Vertically it stands where its two nearest distances to the enclosure are equal — the
    dot below the top bar and the body above the foot of the right wall — because centring
    the box would send the right leg into that foot (10.4 units)."""
    left, bottom, right, top = cavity(enclosure)
    a = bbox(wen)
    dx = (left + right) / 2 - (a[0] + a[2]) / 2
    dy, g_dot, g_body = vertical_shift(enclosure, body, dot, dx)
    shift = Transform(1, 0, 0, 1, dx, dy)
    whole = common_affine(enclosure)
    return whole, whole.transform(shift), (left, bottom, right, top), (dy, g_dot, g_body)


def v1_glyph(font0, font2):
    """v1 as frozen: the enclosure with the bar-and-crossing contour alone, its box centred."""
    enclosure, wen = enclosure_piece(font2), wen_piece(font0, (2,))
    whole, moved_wen, _ = placement_v1(enclosure, wen)
    return _glyph(font0, [(enclosure, whole), (wen, moved_wen)])


def build(font0, font2):
    verify_donors(font0, font2)
    enclosure, wen, body, dot, facts = pieces(font0, font2)
    whole, moved_wen, (left, bottom, right, top), (dy, g_dot, g_body) = placement(enclosure, wen, body, dot)
    plan = [
        ('𠧜', 'guji-plane2.ttf', ENCLOSURE_CONTOURS, enclosure, whole, '外围（𠧜的完整外围：上横之上升出一竖带右上一点的 ⺊，连同冂形的上横与两竖）', '#2563a6'),
        ('閔', 'guji-plane0.ttf', WEN_CONTOURS, wen, moved_wen, '内文（閔门内的文，两条轮廓：第 2 条＝横与交叉两笔，第 7 条＝横上方的点）', '#258054'),
    ]
    parts, pen = [], TTGlyphPen(font0.getGlyphSet())
    for char, font_name, indices, source, transform, role, color in plan:
        if transform.xx * transform.yy - transform.xy * transform.yx <= 0:
            raise ValueError('Reflected source component')
        result = moved(source, transform)
        result.replay(pen)
        src, dst = SVGPathPen(None), SVGPathPen(None)
        source.replay(src)
        result.replay(dst)
        parts.append({
            'source_char': char, 'codepoint': f'U+{ord(char):X}',
            'source_font': font_name, 'contours': list(indices), 'role': role,
            'color': color, 'source_bounds': list(bbox(source)),
            'bounds': list(bbox(result)), 'transform': list(transform),
            'extraction': 'complete contours; one positive affine per component, the same scale for both, the 文 only moved to the middle of the cavity; no trimming, mirroring, redrawing or union',
            'source_path': src.getCommands(), 'path': dst.getCommands(),
        })
    glyph = pen.glyph()
    # Every contour taken from a donor must have reached the glyph: this is the check v1
    # lacked (its 文 was one contour short and nothing counted them).
    if glyph.numberOfContours != len(ENCLOSURE_CONTOURS) + len(WEN_CONTOURS):
        raise ValueError(f'Expected {len(ENCLOSURE_CONTOURS) + len(WEN_CONTOURS)} contours, built {glyph.numberOfContours}')
    distance = _distance(moved(enclosure, whole), moved(wen, moved_wen))
    inner = parts[1]['bounds']
    walls = tuple(v * whole.xx for v in (left, bottom, right, top))     # the cavity in the glyph's own coordinates
    clearance = min(inner[0] - walls[0], inner[1] - walls[1], walls[2] - inner[2], walls[3] - inner[3])
    if distance < MIN_PART_GAP:
        raise ValueError(f'Parts touch or overlap: {distance:.1f}')
    glyph.recalcBounds(font0['glyf'])
    if abs(glyph.yMax - TOP) > 0.5 or glyph.xMin < 0 or glyph.xMax > 1024:
        raise ValueError('yMax must stay 848 to inherit the anchor vertical origin; the glyph must sit in the em')
    return glyph, parts, (distance, clearance, walls), facts, (dy, g_dot, g_body)


def make_recipe(font0, font2):
    glyph, parts, (distance, clearance, walls), facts, (dy, g_dot, g_body) = build(font0, font2)
    scale = parts[0]['transform'][0]
    return {
        'schema': 2, 'scheme': 'compose',
        'construction': 'enclosure-of-u209dc-and-inner-wen-of-u9594',
        'revision': VERSION, 'revision_note': REVISION_NOTE,
        'description': 'U+E719：康熙 @732 𠧜条「【字彙補】同西。亦作〈⿵⿱⺊冂文〉」的合体字，𠧜的外围内写文；仅小字，完整构形不得用 𠧜 或两个字符代替。',
        'units_per_em': 1024, 'font': 'guji-plane0.ttf',
        'generator': 'tools/dataset/guji_bu_jiong_wen_components.py',
        'scan_source': 'tools/dataset/font-sources/e719-scan-original.png',
        'descriptive_ids': '⿵⿱⺊冂文',
        'unicode_status': 'independent-codepoint-not-confirmed',
        'unicode_note': '本地 CHISE 快照（Basic＋Ext-B）里带 ⿱⺊冂 外围的编码字有 10 个（𠧖、𠧜、𠧰、𠧼、𠨇、𠨌、𤩡、𥹟、𦼣、𫯱），没有一个内含文，也没有任何 IDS 同时含文与冂。站方与 ctext 把它写成已编码的近邻 𠧜（⿵⿱⺊冂女，「亦作𠧜」），而同一段的下一句正是「𠧜字原从文，不从女」；用户判定站方以 𠧜 顶替是错误的，不采纳。IRG WS2024 库对 ⿵⿱⺊冂文、⺊冂文 均 Record Not Found。',
        'donor_glyph_sha256': dict(DONOR_INTERNAL),
        'external_donors': [{
            'font': 'guji-preview-grid/public/fonts/guji-plane2.ttf',
            'font_sha256': hashlib.sha256(FONT2.read_bytes()).hexdigest(),
            'glyph_sha256': dict(DONOR_EXTERNAL),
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
            'max_chamfer': GATE,
            'min_component_gap_units': MIN_PART_GAP,
            'measured_min_component_distance_units': round(distance, 2),
            'measured_cavity_clearance_units': round(clearance, 2),
            'cavity_native_units': [round(v, 2) for v in walls],
            'wen_contours_of_donor': facts['inside_the_門'],
            'wen_position': {
                'across': "the 文's box centred in the cavity",
                'vertical': 'the dot and the body equally far from the enclosure, solved on the exact outlines (vertical_shift); centring the box instead sends the right leg to within 10.4 units of the foot of the right wall',
                'shift_native_units': round(dy, 2),
                'dot_to_top_bar_units': round(g_dot * scale, 2), 'body_to_wall_foot_units': round(g_body * scale, 2),
            },
            'note': 'Part-separation gate: the 文 stays at least 16 units from the enclosure everywhere, both by exact outline distance (measured_min_component_distance_units) and as the smallest distance from its box to the cavity walls (measured_cavity_clearance_units). Both parts are at native size: the 文 is the one 閔 holds (both of its contours), moved into the middle of the cavity across and to equal clearance vertically; nothing is scaled but the whole (848/859). The scan score is a regression tripwire, not a target: the glyph follows the small font, not the woodblock (see chamfer-calibration-v2.json).',
        },
        'note': 'Two complete native components: the enclosure is 𠧜 c0 (one contour, ⿱⺊冂), the 文 is 閔 c2 and c7 (the bar with the crossing strokes, and the dot above them). The 文 is centred across the cavity and stands as far below the top bar with its dot as its right leg stands above the foot of the right wall; one affine (848/859) centres the whole in the em with its top on 848. No standard codepoint or donor font is altered.',
    }


def label_font(size):
    for path in ('/System/Library/Fonts/PingFang.ttc',
                 '/System/Library/Fonts/Supplemental/Arial Unicode.ttf'):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _hijack(font, cp, item):
    name = font.getBestCmap().get(cp) or f'uni{cp:04X}'
    # Decompile the metric tables at the original glyph count before growing it.
    len(font['hmtx'].metrics)
    if 'vmtx' in font:
        len(font['vmtx'].metrics)
    font['glyf'][name] = item
    if name not in font.getGlyphOrder():
        font.setGlyphOrder(font.getGlyphOrder() + [name])
    for table in font['cmap'].tables:
        if not table.isUnicode():
            continue
        if table.format == 12 or (table.format == 4 and cp <= 0xFFFF):
            table.cmap[cp] = name
    font['maxp'].numGlyphs = len(font.getGlyphOrder())
    font['hmtx'][name] = (1024, item.xMin)
    font['hhea'].numberOfHMetrics = len(font['hmtx'].metrics)
    if 'vmtx' in font:
        font['vmtx'][name] = (1024, 870 - item.yMax)
        font['vhea'].numberOfVMetrics = len(font['vmtx'].metrics)


def _glyph(font0, pieces_):
    pen = TTGlyphPen(font0.getGlyphSet())
    for rec, transform in pieces_:
        moved(rec, transform).replay(pen)
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    return glyph


def _placed(font0, enclosure, wen, body, dot, shift=Transform()):
    """The pair with the 文 moved by an extra native shift, for the calibration controls."""
    whole, moved_wen, _, _ = placement(enclosure, wen, body, dot)
    return _glyph(font0, [(enclosure, whole), (wen, moved_wen.transform(shift))])


def _memory_font(font0, glyph, extra=()):
    """font0 with the composition in slot E702 and controls in a few private slots, in memory only."""
    _hijack(font0, 0xE702, glyph)
    for cp, item in extra:
        _hijack(font0, cp, item)
    blob = BytesIO()
    font0.save(blob)
    return ImageFont.truetype(BytesIO(blob.getvalue()), 220)


def calibrate(font0, font2, glyph, parts):
    """Record the scan metric's limits without changing production fonts."""
    from guji_pua_patch import norm_ink, chamfer
    enclosure, wen, body, dot, _ = pieces(font0, font2)
    whole, moved_wen, _, _ = placement(enclosure, wen, body, dot)
    v1 = v1_glyph(font0, font2)
    frozen_v1 = json.loads(RECIPES[1].read_text())
    if hashlib.sha256(v1.compile(font0['glyf'])).hexdigest() != frozen_v1['approved_glyph']['compiled_sha256']:
        raise ValueError('The v1 control does not rebuild to the frozen v1 glyph')
    face = _memory_font(font0, glyph, [
        (0x4EBA, _glyph(font0, [(enclosure, whole)])),
        (0x4E00, _glyph(font0, [(wen, moved_wen)])),
        (0x4E01, _placed(font0, enclosure, wen, body, dot, Transform(1, 0, 0, 1, 1.0, 30.0))),
        (0x4E02, v1),
    ])
    face0 = ImageFont.truetype(str(FONT0), 220)
    face2 = ImageFont.truetype(str(FONT2), 220)
    mask = norm_ink(np.asarray(Image.open(MASK).convert('L')) < 128)
    scores = {}
    for label, cp, f in [('composition-v2', 0xE702, face), ('enclosure-only', 0x4EBA, face), ('wen-only', 0x4E00, face),
                         ('alternative-wen-30-units-higher', 0x4E01, face), ('v1-文-without-its-dot', 0x4E02, face),
                         ('𠧜-⿵⿱⺊冂女-enclosure-donor', 0x209DC, face2),
                         ('𠧰-⿵⿱⺊冂⿱二口', 0x209F0, face2), ('𠬦-⿵⿱丿冂又', 0x20B26, face2), ('卣-⿱⺊囙', 0x5363, face0),
                         ('閔-⿵門文-wen-donor', 0x9594, face0), ('文-standalone', 0x6587, face0), ('西-U+897F-gloss', 0x897F, face0)]:
        image = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(image).text((44, 44), chr(cp), font=f, fill=0)
        scores[label] = float(chamfer(norm_ink(np.asarray(image) < 128), mask))
    output = ROOT / f'docs/research/evidence/e719/chamfer-calibration-v{VERSION}.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'method': 'norm_ink128 and PIL220 at (44,44), matching patcher; temporary diagnostic slots in memory only',
        'input': str(MASK.relative_to(ROOT)),
        'input_sha256': hashlib.sha256(MASK.read_bytes()).hexdigest(),
        'gate': GATE, 'scores': {k: round(v, 3) for k, v in scores.items()},
        'glyph_sha256': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(),
        'v1_glyph_sha256': frozen_v1['approved_glyph']['compiled_sha256'],
        'decision': DECISION,
    }, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: round(v, 3) for k, v in scores.items()}, ensure_ascii=False))


def production_bytes(font0, glyph):
    """The font as it is in production when it already holds this glyph, else a scratch copy."""
    name = font0.getBestCmap().get(CP)
    if name is not None and font0['glyf'][name].compile(font0['glyf']) == glyph.compile(font0['glyf']):
        return FONT0.read_bytes()
    return scratch_bytes(CP, glyph)


def scratch_bytes(cp, glyph):
    """A scratch copy of the production font with glyph in slot cp, as bytes. Each call
    starts from the production file, so one version's copy never shows another's glyph."""
    with TTFont(FONT0, recalcTimestamp=False) as scratch:
        _hijack(scratch, cp, glyph)
        blob = BytesIO()
        scratch.save(blob)
    return blob.getvalue()


def preview(font0, font2, glyph, parts):
    FIGURES.mkdir(parents=True, exist_ok=True)
    font_bytes = production_bytes(font0, glyph)
    face = ImageFont.truetype(BytesIO(font_bytes), 212)
    donor_face = ImageFont.truetype(str(FONT2), 212)
    v1_bytes = scratch_bytes(CP, v1_glyph(font0, font2))
    v1 = ImageFont.truetype(BytesIO(v1_bytes), 212)
    image = Image.new('RGB', (1080, 340), '#f8f6f1')
    draw = ImageDraw.Draw(image)
    for i, label in enumerate(['732 页原刻', 'U+209DC（取外围）', 'U+9594（取门内的文）', '组合 U+E719 v2']):
        draw.text((135 + i * 270, 28), label, font=label_font(19), fill='#222', anchor='mm')
    scan = Image.open(SCAN).convert('RGB')
    scan = scan.resize((round(scan.width * 242 / scan.height), 242))
    image.paste(scan, (14 + (242 - scan.width) // 2, 70))
    draw.text((405, 185), '\U000209DC', font=donor_face, fill='#222', anchor='mm')
    draw.text((675, 185), '閔', font=face, fill='#222', anchor='mm')
    draw.text((945, 185), chr(CP), font=face, fill='#222', anchor='mm')
    image.save(FIGURES / f'result-comparison-v{VERSION}.png')
    small = Image.new('RGB', (1030, 400), '#f8f6f1')
    d = ImageDraw.Draw(small)
    d.text((25, 18), f'U+E719 v{VERSION}：16 / 24 / 32 / 48 px，横排与竖排', font=label_font(22), fill='#222')
    text = '亦作' + chr(CP) + '。同'
    for i, size in enumerate([16, 24, 32, 48]):
        f = ImageFont.truetype(BytesIO(font_bytes), size)
        x = 25 + i * 235
        d.text((x, 67), f'{size}px', font=label_font(18), fill='#555')
        d.text((x, 108), text, font=f, fill='#222')
        for j, c in enumerate(text):
            d.text((x + 55, 160 + j * size), c, font=f, fill='#222')
    small.save(FIGURES / f'small-text-context-v{VERSION}.png')
    # What changed from v1, at a size where every stroke can be seen, and at app sizes.
    revision = Image.new('RGB', (1080, 620), '#f8f6f1')
    r = ImageDraw.Draw(revision)
    for i, label in enumerate(['v1（已入库的那一版）', f'v{VERSION}', '閔 U+9594', '文 U+6587']):
        r.text((135 + i * 270, 28), label, font=label_font(19), fill='#222', anchor='mm')
    r.text((135, 210), chr(CP), font=v1, fill='#222', anchor='mm')
    r.text((405, 210), chr(CP), font=face, fill='#222', anchor='mm')
    r.text((675, 210), '閔', font=face, fill='#222', anchor='mm')
    r.text((945, 210), '文', font=face, fill='#222', anchor='mm')
    r.text((25, 388), f'同一串字，v1 与 v{VERSION}：16 / 24 / 32 / 48 px', font=label_font(22), fill='#222')
    for col, size in enumerate([16, 24, 32, 48]):
        x = 40 + col * 262
        f_new = ImageFont.truetype(BytesIO(font_bytes), size)
        f_old = ImageFont.truetype(BytesIO(v1_bytes), size)
        r.text((x, 432), f'{size}px', font=label_font(18), fill='#555')
        r.text((x, 458), '亦作' + chr(CP) + '。', font=f_old, fill='#222')
        r.text((x, 458 + size + 22), '亦作' + chr(CP) + '。', font=f_new, fill='#222')
    r.text((25, 592), '上行 v1，下行 v2', font=label_font(17), fill='#555')
    revision.save(FIGURES / f'revision-v1-v{VERSION}.png')
    contour_figure(font0, font2, parts)
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><g transform="matrix(1 0 0 -1 0 870)">'
    svg += ''.join(f'<path d="{p["path"]}" fill="{p["color"]}"/>' for p in parts)
    (FIGURES / f'components-v{VERSION}.svg').write_text(svg + '</g></svg>\n')


PALETTE = ['#2563a6', '#d43a2f', '#258054', '#e08a00', '#7a3fb5', '#0f9c9c', '#c2187e', '#6b5a2a', '#111111']


def _outline(draw, rec, color, to_px, width=3):
    """Draw a recording as its outline, edge by edge, so each contour stays a separate loop."""
    points, edges = _sample(rec)
    for s, e in edges:
        draw.line([to_px(s), to_px(e)], fill=color, width=width)


def contour_figure(font0, font2, parts):
    """Every contour of the donors and of the glyph in its own colour, numbered as in the donor.
    The figure v1 lacked: its 文 was one contour short and no figure showed the loops."""
    S = 0.36
    image = Image.new('RGB', (1290, 480), 'white')
    d = ImageDraw.Draw(image)
    enclosure, wen, body, dot, facts = pieces(font0, font2)
    frame_tf, inner_tf = Transform(*parts[0]['transform']), Transform(*parts[1]['transform'])
    panels = [
        ('閔 U+9594：8 条轮廓', contours(font0, '閔'), Transform()),
        ('U+209DC：3 条轮廓', contours(font2, '𠧜'), Transform()),
        (f'U+E719 v{VERSION}：外围、文的横与交叉、文的点', [moved(enclosure, frame_tf), moved(body, inner_tf), moved(dot, inner_tf)],
         Transform()),
    ]
    for i, (title, recs, _tf) in enumerate(panels):
        x0, base = i * 430 + 20, 60 + 870 * S
        to_px = lambda p: (x0 + p[0] * S, base - p[1] * S)
        d.text((i * 430 + 215, 28), title, font=label_font(18), fill='#222', anchor='mm')
        colors = [parts[0]['color'], parts[1]['color'], '#d9480f'] if i == 2 else PALETTE
        for k, rec in enumerate(recs):
            color = colors[k % len(colors)]
            _outline(d, rec, color, to_px)
            if i < 2:
                b = bbox(rec)
                cx, cy = x0 + (b[0] + b[2]) / 2 * S, base - (b[1] + b[3]) / 2 * S
                d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill='white', outline='black')
                d.text((cx, cy), str(k), font=label_font(15), fill='black', anchor='mm')
    d.text((20, 458), '閔：0 与 1 是門的两半，3–6 是門里的孔，门内的文是 2（横与交叉）和 7（点）。v1 只取了 2。',
           font=label_font(17), fill='#444')
    image.save(FIGURES / f'contours-v{VERSION}.png')


def query_image(font0, glyph):
    """The composition rendered the way the patcher measures it: a query for the sweep."""
    face = _memory_font(font0, glyph)
    image = Image.new('L', (440, 440), 255)
    ImageDraw.Draw(image).text((44, 44), chr(0xE702), font=face, fill=0)
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write-recipe', action='store_true')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--calibrate', action='store_true')
    parser.add_argument('--query', help='write the composition as a sweep query PNG here')
    args = parser.parse_args()
    with TTFont(FONT0, recalcTimestamp=False) as font0, TTFont(FONT2, recalcTimestamp=False) as font2:
        recipe = make_recipe(font0, font2)
        if args.write_recipe:
            RECIPE.write_text(json.dumps(recipe, ensure_ascii=False, indent=2) + '\n')
        elif RECIPE.exists():
            if json.loads(RECIPE.read_text()) != recipe:
                raise SystemExit('Rebuilt recipe differs from frozen data')
        else:
            # Before the freeze: the rough composition for the same-form search.
            print(f'No frozen recipe at {RECIPE.name} yet; this is the rough composition')
        glyph, parts, (distance, clearance, walls), facts, (dy, g_dot, g_body) = build(font0, font2)
        print(json.dumps({'revision': VERSION, 'digest': recipe['approved_glyph']['compiled_sha256'],
                          'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                          'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax],
                          'metrics': recipe['metrics'],
                          'wen_contours': list(WEN_CONTOURS), 'inside_the_門': facts['inside_the_門'],
                          'min_component_distance_units': round(distance, 2),
                          'cavity_clearance_units': round(clearance, 2),
                          'cavity_native_units': [round(v, 1) for v in walls],
                          'wen_vertical_shift_native': round(dy, 2),
                          'dot_to_top_bar_native': round(g_dot, 2), 'body_to_wall_foot_native': round(g_body, 2),
                          'components': [{k: p[k] for k in ('contours', 'source_bounds', 'bounds', 'transform')}
                                         for p in parts]}, ensure_ascii=False))
        if args.query:
            path = Path(args.query)
            path.parent.mkdir(parents=True, exist_ok=True)
            query_image(font0, glyph).save(path)
            print('wrote', path)
        if args.preview:
            preview(font0, font2, glyph, parts)
        if args.calibrate:
            calibrate(font0, font2, glyph, parts)


if __name__ == '__main__':
    main()
