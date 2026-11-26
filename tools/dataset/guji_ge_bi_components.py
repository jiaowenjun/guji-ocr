#!/usr/bin/env python3
"""Rebuild U+E718 ⿰革鼻 from complete small-font components.

Default checks the frozen recipe without writing a font. --write-recipe writes
the authoring JSON; production insertion uses guji_pua_patch.py. --preview renders
production bytes after insertion or an in-memory diagnostic font before it.
--calibrate records scan-distance controls. Neither option writes a font.

Left-right composition with one internal and one external donor. The station
paragraph and the draft write the form as the two real characters 革鼻 in angle
brackets; the woodblock of @713 prints it under 欛 in the 𠥖 entry, one small
character tall and two small columns wide, 革 and 鼻 one column each.

䩿 is ⿰革賁: its c0 with the counters c7-c9 is the complete 革, at the width the
family gives 革 on the left of ⿰革X. 𩫬 is ⿰高鼻: its c0 (自), c1 (田), c4 (丌
with the bar) and the counters c7-c13 are the complete 鼻, at the size the family
gives 鼻 on the right of ⿰X鼻 (䶏 ⿰弟鼻 draws it within three percent of the same
box).

The glyph follows the small font, not the woodblock: both halves keep their
native size. In both donors the 革 horizontal and the 丌 bar lie in the same
rows, and the woodblock prints them as one broken line with a gap of three to
four pixels, so the 鼻 moves right until the bar clears the end of the 革
horizontal by one stroke height, and one scale then fits the pair: tall as
848/861, as wide as the em allows (about five percent narrower than that). The
woodblock's 革 is smaller than its 鼻 and its strokes are bolder; the scan score
is recorded as a tripwire and is not fitted.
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
from fontTools.pens.basePen import BasePen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

from guji_songti_components import bbox, contours, moved

ROOT = Path(__file__).resolve().parents[2]
FONT0 = ROOT / 'guji-preview-grid/public/fonts/guji-plane0.ttf'
FONT2 = ROOT / 'guji-preview-grid/public/fonts/guji-plane2.ttf'
RECIPE = ROOT / 'tools/dataset/font-sources/e718-songti-v1.json'
SCAN = ROOT / 'tools/dataset/font-sources/e718-scan-original.png'
MASK = ROOT / 'tools/dataset/font-sources/e718-scan-mask.png'
FIGURES = ROOT / 'docs/research/figures/e718'
CP = 0xE718
# 䩿 lives in the target font; 𩫬 is one plane up in the same family.
DONOR_INTERNAL = {'4A7F': '317838ce816dbc1092a6b3f4a3124e2e6880f4f5fa72373b421afd03410c1897'}
DONOR_EXTERNAL = {'29AEC': '778576a4870f2db1794398322d07dd2651721ba8e7575276f23ecfda2319ebde'}
# 䩿 c0 is 革's whole outline and c7-c9 its counters. 𩫬 c0 is 自, c1 田, c4
# the 丌 bar with both legs, c7-c9 the counters of 自 and c10-c13 those of 田.
GE_CONTOURS, BI_CONTOURS = (0, 7, 8, 9), (0, 1, 4, 7, 8, 9, 10, 11, 12, 13)
# The anchor's top: the inserted glyph inherits the anchor's vmtx [1024, 22].
TOP = 848.0
# The 革 horizontal and the 丌 bar share their rows in the donors, so the 鼻 sits
# far enough right that one stroke height (the horizontal is 40 units thick) is
# left between the two ends. The woodblock shows the same broken line, three to
# four pixels apart in an 87-pixel glyph.
HORIZONTAL_BREAK = 40.0
# The pair fills the em the way its neighbours do (䩿, 䶏 and 𩫬 span 976-981).
TARGET_WIDTH = 1000.0
# The halves stay at least this far apart everywhere; the series' left-right floor.
MIN_PART_GAP = 16.0
GATE = 3.0
DECISION = (
    'The scan score is a regression tripwire here, not a target: the glyph follows the small font, '
    'not the woodblock (user rule, 2026-11-26). Both halves keep their native size, the size the family '
    'gives 革 in 䩿 and 鼻 in ⿰X鼻. The woodblock is bolder than the Song face and its 革 is smaller than '
    'its 鼻 (89 against 101 px), so 嬶 and 䶏 score closer to the scan than the composition does, and so '
    'does the alternative with the 革 squeezed to the woodblock margins. That alternative is recorded, '
    'not adopted: it would make this the one ⿰革X in the font with a smaller 革. The gate rejects a '
    'missing half (left-only and right-only) and lets the composition through; identity rests on the '
    'station paragraph 〈革鼻〉, the donors the user named, the woodblock cell under 欛 and the complete-component '
    'provenance. The score also moves with the sampling phase of thin horizontals (the same outline can '
    'differ by a fifth in normalised ink), so differences under about 0.3 are not evidence.'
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


class _FlattenPen(BasePen):
    """Exact-geometry sampler: curves become short polylines, one closed list per
    contour, so part distances can be taken without a rasteriser and no edge is
    invented between contours."""
    def __init__(self, steps=24):
        super().__init__(None)
        self.polys, self.steps, self.cur = [], steps, None

    def _moveTo(self, p):
        self.polys.append([p])
        self.cur = p

    def _lineTo(self, p):
        self.polys[-1].append(p)
        self.cur = p

    def _closePath(self):
        if self.cur != self.polys[-1][0]:
            self.polys[-1].append(self.polys[-1][0])
        self.cur = self.polys[-1][0]

    def _curveToOne(self, p1, p2, p3):
        p0 = self.cur
        for i in range(1, self.steps + 1):
            t = i / self.steps
            m = 1 - t
            self.polys[-1].append((m*m*m*p0[0] + 3*m*m*t*p1[0] + 3*m*t*t*p2[0] + t*t*t*p3[0],
                                   m*m*m*p0[1] + 3*m*m*t*p1[1] + 3*m*t*t*p2[1] + t*t*t*p3[1]))
        self.cur = p3


def _sample(rec):
    """(points, edges) of an outline; every closing edge is a real edge."""
    pen = _FlattenPen()
    rec.replay(pen)
    points = np.array([p for poly in pen.polys for p in poly], dtype=float)
    edges = np.array([edge for poly in pen.polys for edge in zip(poly, poly[1:])], dtype=float)
    return points, edges.reshape(-1, 2, 2)


def _distance(a, b):
    """Smallest distance between two outlines. Straight edges are not subdivided
    by the sampler, so point-to-point would overstate."""
    (pa, ea), (pb, eb) = _sample(a), _sample(b)
    best = float('inf')
    for p, (s, e) in ((pa, (eb[:, 0], eb[:, 1])), (pb, (ea[:, 0], ea[:, 1]))):
        d = e - s
        t = np.clip(((p[:, None, :] - s[None, :, :]) * d[None, :, :]).sum(-1)
                    / np.maximum((d * d).sum(-1), 1e-12)[None, :], 0, 1)
        foot = s[None, :, :] + t[..., None] * d[None, :, :]
        best = min(best, float(np.sqrt(((p[:, None, :] - foot) ** 2).sum(-1)).min()))
    return best


def pieces(font0, font2):
    outlines_ge, outlines_bi = contours(font0, '䩿'), contours(font2, '𩫬')
    if len(outlines_ge) != 12 or len(outlines_bi) != 17:
        raise ValueError('Donor contour inventory changed')
    ge, bi = RecordingPen(), RecordingPen()
    for i in GE_CONTOURS:
        outlines_ge[i].replay(ge)
    for i in BI_CONTOURS:
        outlines_bi[i].replay(bi)
    return ge, bi


def _crossings(edges, y):
    """x where an outline's edges meet the horizontal line at height y."""
    s, e = edges[:, 0], edges[:, 1]
    hit = (s[:, 1] - y) * (e[:, 1] - y) <= 0
    if not hit.any():
        return None
    s, e = s[hit], e[hit]
    with np.errstate(divide='ignore', invalid='ignore'):
        x = s[:, 0] + (e[:, 0] - s[:, 0]) * (y - s[:, 1]) / (e[:, 1] - s[:, 1])
    return x[np.isfinite(x)]


def broken_line(ge, bi):
    """(right end of the 革 horizontal, left end of the 丌 bar) where the outlines meet the
    height of the horizontal's tip, the row the bar runs collinear with it."""
    pg, eg = _sample(ge)
    eb = _sample(bi)[1]
    y = float(pg[pg[:, 0] >= pg[:, 0].max() - 1][:, 1].mean())
    left_end, bar = _crossings(eg, y), _crossings(eb, y)
    if left_end is None or bar is None:
        raise ValueError('The 丌 bar is not collinear with the 革 horizontal any more')
    return float(left_end.max()), float(bar.min())


def placement(ge, bi, break_units=HORIZONTAL_BREAK):
    """(common affine, the 鼻's shift in native units). Native heights are kept (tall as
    848/861) and the pair fills TARGET_WIDTH, centred in the em. The 鼻 takes the smallest
    shift to the right at which its exact outline distance from the 革 is break_units after
    scaling, so no placement can overlap by accident whatever was done to the halves."""
    a, b = bbox(ge), bbox(bi)
    scale_y = TOP / max(a[3], b[3])
    shift = float(break_units)
    for _ in range(3):                    # the shift sets the width, the width sets the scale
        def scale_x(at):
            return TARGET_WIDTH / (max(a[2], b[2] + at) - min(a[0], b[0] + at))
        low, high = shift - break_units, shift + 400.0
        for _ in range(40):
            mid = (low + high) / 2
            if _distance(ge, moved(bi, Transform(1, 0, 0, 1, mid, 0))) < break_units / scale_x(mid):
                low = mid
            else:
                high = mid
        shift = high
    if _distance(ge, moved(bi, Transform(1, 0, 0, 1, shift, 0))) < break_units / scale_x(shift):
        raise ValueError('No shift within 400 units separates the halves')
    left, right = min(a[0], b[0] + shift), max(a[2], b[2] + shift)
    whole = Transform(scale_x(shift), 0, 0, scale_y, 512 - scale_x(shift) * (left + right) / 2,
                      TOP - scale_y * max(a[3], b[3]))
    return whole, shift


def build(font0, font2):
    verify_donors(font0, font2)
    ge, bi = pieces(font0, font2)
    # Donor invariant the layout rests on: the bar starts a little left of the
    # horizontal's end, in the same rows.
    overlap = broken_line(ge, bi)[0] - broken_line(ge, bi)[1]
    if not 0 < overlap < 60:
        raise ValueError(f'The 丌 bar no longer meets the 革 horizontal: overlap {overlap:.1f}')
    whole, shift = placement(ge, bi)
    moved_bi = whole.transform(Transform(1, 0, 0, 1, shift, 0))
    plan = [
        ('䩿', 'guji-plane0.ttf', GE_CONTOURS, ge, whole, '左革（䩿的完整左半：廿、口中、长横与中竖，含三个字腔）', '#2563a6'),
        ('𩫬', 'guji-plane2.ttf', BI_CONTOURS, bi, moved_bi, '右鼻（𩫬的完整右半：自、田、丌，含七个字腔）', '#258054'),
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
            'extraction': 'complete contours; one positive affine per component, both with the same scale and the 鼻 shifted right along the baseline; no trimming, mirroring, redrawing or union',
            'source_path': src.getCommands(), 'path': dst.getCommands(),
        })
    distance = _distance(moved(ge, whole), moved(bi, moved_bi))
    if distance < MIN_PART_GAP:
        raise ValueError(f'Parts touch or overlap: {distance:.1f}')
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    if abs(glyph.yMax - TOP) > 0.5 or glyph.xMin < 0 or glyph.xMax > 1024:
        raise ValueError('yMax must stay 848 to inherit the anchor vertical origin; the glyph must sit in the em')
    if abs((glyph.xMax - glyph.xMin) - TARGET_WIDTH) > 1:
        raise ValueError('The pair does not fill TARGET_WIDTH')
    return glyph, parts, (distance, shift, overlap)


def make_recipe(font0, font2):
    glyph, parts, (distance, shift, overlap) = build(font0, font2)
    return {
        'schema': 2, 'scheme': 'compose',
        'construction': 'left-component-of-u4a7f-and-right-component-of-u29aec',
        'description': 'U+E718：康熙 @713 𠥖条「【篇海】刀欛〈革鼻〉刀」的革左鼻右合体字；仅小字，完整构形不得用革、鼻两个字符或䩿、𩫬代替。',
        'units_per_em': 1024, 'font': 'guji-plane0.ttf',
        'generator': 'tools/dataset/guji_ge_bi_components.py',
        'scan_source': 'tools/dataset/font-sources/e718-scan-original.png',
        'descriptive_ids': '⿰革鼻',
        'unicode_status': 'independent-codepoint-not-confirmed',
        'unicode_note': '本地 CHISE 快照（Basic＋Ext-B）里没有任何同时含革、鼻的编码字；⿰X鼻 一族（䶏 ⿰弟鼻、嬶 ⿰女鼻、𪖤 ⿰危鼻、𩫬 ⿰高鼻等 25 字）的左旁都不是革。站方与金标以〈革鼻〉描述式转写（革 U+9769、鼻 U+9F3B 皆常规字，pua_other=[]），原刻刻在「欛」的正下方，横跨两个小列的宽度（44×52 像素，革、鼻各占一列），高度与小字相当。IRG WS2024 库对 ⿰革鼻、革鼻、⿰鼻革 均 Record Not Found。',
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
            'horizontal_break_units': HORIZONTAL_BREAK,
            'bi_shift_units_native': round(shift, 2),
            'bar_start_under_horizontal_units_native': round(overlap, 2),
            'note': 'Part-separation gate: the 革 and the 鼻 stay at least 16 units apart everywhere (measured_min_component_distance_units, exact outline geometry including closing edges). Both halves keep their native size, as the family draws them in 䩿 and in ⿰X鼻; the 鼻 is shifted bi_shift_units_native (native units) to the right so that horizontal_break_units, one stroke height, separate the 革 horizontal and the 丌 bar, which the donors put in the same rows (bar_start_under_horizontal_units_native) and the woodblock prints as one broken line. The scan score is a regression tripwire, not a target: the glyph follows the small font, not the woodblock (see chamfer-calibration.json).',
        },
        'note': 'Two complete native components, fourteen contours, left-right. 革 = 䩿 c0 with counters c7-c9; 鼻 = 𩫬 c0, c1, c4 with counters c7-c13, both at native size. The 鼻 is shifted right so that its 丌 bar clears the 革 horizontal by one stroke height; then one affine (tall 848/861, wide enough to fill 1000 units) centred in the em. No standard codepoint or donor font is altered.',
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


def _glyph(font0, pieces):
    pen = TTGlyphPen(font0.getGlyphSet())
    for rec, transform in pieces:
        moved(rec, transform).replay(pen)
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    return glyph


def _placed(font0, ge, bi, break_units=HORIZONTAL_BREAK):
    """The pair under a placement of its own, for the calibration controls."""
    whole, shift = placement(ge, bi, break_units)
    return _glyph(font0, [(ge, whole), (bi, whole.transform(Transform(1, 0, 0, 1, shift, 0)))])


def _woodblock_margins(ge, bi):
    """The 革 squeezed to where the woodblock puts it (its top 5 px and its bottom 8 px
    inside the 鼻's 101 px), at native width: the alternative the scan score prefers."""
    a, b = bbox(ge), bbox(bi)
    height = b[3] - b[1]
    top, bottom = b[3] - 5 / 101 * height, b[1] + 8 / 101 * height
    scale = (top - bottom) / (a[3] - a[1])
    return moved(ge, Transform(1, 0, 0, scale, 0, (top + bottom) / 2 - scale * (a[3] + a[1]) / 2))


def calibrate(font0, font2, glyph, parts):
    """Record the scan metric's limits without changing production fonts."""
    from guji_pua_patch import norm_ink, chamfer
    ge, bi = pieces(font0, font2)
    whole = Transform(*parts[0]['transform'])
    _hijack(font0, 0xE702, glyph)
    _hijack(font0, 0x4EBA, _glyph(font0, [(ge, whole)]))
    _hijack(font0, 0x4E00, _glyph(font0, [(bi, Transform(*parts[1]['transform']))]))
    # The 鼻 as far right as the separation floor alone asks.
    _hijack(font0, 0x4E01, _placed(font0, ge, bi, MIN_PART_GAP))
    # The 革 where the woodblock puts it, smaller than the 鼻.
    _hijack(font0, 0x4E03, _placed(font0, _woodblock_margins(ge, bi), bi))
    blob = BytesIO()
    font0.save(blob)
    face = ImageFont.truetype(BytesIO(blob.getvalue()), 220)
    face0 = ImageFont.truetype(str(FONT0), 220)
    face2 = ImageFont.truetype(str(FONT2), 220)
    mask = norm_ink(np.asarray(Image.open(MASK).convert('L')) < 128)
    scores = {}
    for label, cp, f in [('composition', 0xE702, face), ('left-only', 0x4EBA, face), ('right-only', 0x4E00, face),
                         ('alternative-bi-at-the-separation-floor', 0x4E01, face),
                         ('alternative-ge-at-woodblock-margins', 0x4E03, face),
                         ('䩿-⿰革賁-donor', 0x4A7F, face0), ('䶏-⿰弟鼻', 0x4D8F, face0), ('嬶-⿰女鼻', 0x5B36, face0),
                         ('革-standalone', 0x9769, face0), ('鼻-standalone', 0x9F3B, face0),
                         ('𩫬-⿰高鼻-donor', 0x29AEC, face2), ('𪖤-⿰危鼻', 0x2A5A4, face2), ('headword-𠥖', 0x20956, face2)]:
        image = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(image).text((44, 44), chr(cp), font=f, fill=0)
        scores[label] = float(chamfer(norm_ink(np.asarray(image) < 128), mask))
    output = ROOT / 'docs/research/evidence/e718/chamfer-calibration.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'method': 'norm_ink128 and PIL220 at (44,44), matching patcher; temporary diagnostic slots in memory only',
        'input': str(MASK.relative_to(ROOT)),
        'input_sha256': hashlib.sha256(MASK.read_bytes()).hexdigest(),
        'gate': GATE, 'scores': {k: round(v, 3) for k, v in scores.items()},
        'glyph_sha256': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(),
        'decision': DECISION,
    }, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: round(v, 3) for k, v in scores.items()}, ensure_ascii=False))


def preview(font0, font2, glyph, parts):
    FIGURES.mkdir(parents=True, exist_ok=True)
    name = font0.getBestCmap().get(CP)
    if name is not None:
        if font0['glyf'][name].compile(font0['glyf']) != glyph.compile(font0['glyf']):
            raise ValueError('Production E718 differs from rebuilt composition')
        font_bytes = FONT0.read_bytes()
    else:
        _hijack(font0, CP, glyph)
        blob = BytesIO()
        font0.save(blob)
        font_bytes = blob.getvalue()
    face = ImageFont.truetype(BytesIO(font_bytes), 212)
    donor_face = ImageFont.truetype(str(FONT2), 212)
    image = Image.new('RGB', (1080, 340), '#f8f6f1')
    draw = ImageDraw.Draw(image)
    for i, label in enumerate(['713 页原刻', 'U+4A7F（取左半革）', 'U+29AEC（取右半鼻）', '组合 U+E718']):
        draw.text((135 + i * 270, 28), label, font=label_font(19), fill='#222', anchor='mm')
    scan = Image.open(SCAN).convert('RGB')
    scan = scan.resize((round(scan.width * 242 / scan.height), 242))
    image.paste(scan, (14 + (242 - scan.width) // 2, 70))
    draw.text((405, 185), '䩿', font=face, fill='#222', anchor='mm')
    draw.text((675, 185), '\U00029AEC', font=donor_face, fill='#222', anchor='mm')
    draw.text((945, 185), chr(CP), font=face, fill='#222', anchor='mm')
    image.save(FIGURES / 'result-comparison.png')
    small = Image.new('RGB', (1030, 400), '#f8f6f1')
    d = ImageDraw.Draw(small)
    d.text((25, 18), 'U+E718：16 / 24 / 32 / 48 px，横排与竖排', font=label_font(22), fill='#222')
    text = '刀欛' + chr(CP) + '刀'
    for i, size in enumerate([16, 24, 32, 48]):
        f = ImageFont.truetype(BytesIO(font_bytes), size)
        x = 25 + i * 235
        d.text((x, 67), f'{size}px', font=label_font(18), fill='#555')
        d.text((x, 108), text, font=f, fill='#222')
        for j, c in enumerate(text):
            d.text((x + 55, 160 + j * size), c, font=f, fill='#222')
    small.save(FIGURES / 'small-text-context.png')
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><g transform="matrix(1 0 0 -1 0 870)">'
    svg += ''.join(f'<path d="{p["path"]}" fill="{p["color"]}"/>' for p in parts)
    (FIGURES / 'components.svg').write_text(svg + '</g></svg>\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write-recipe', action='store_true')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--calibrate', action='store_true')
    args = parser.parse_args()
    with TTFont(FONT0, recalcTimestamp=False) as font0, TTFont(FONT2, recalcTimestamp=False) as font2:
        recipe = make_recipe(font0, font2)
        if args.write_recipe:
            RECIPE.write_text(json.dumps(recipe, ensure_ascii=False, indent=2) + '\n')
        elif json.loads(RECIPE.read_text()) != recipe:
            raise SystemExit('Rebuilt recipe differs from frozen data')
        glyph, parts, (distance, shift, overlap) = build(font0, font2)
        print(json.dumps({'digest': recipe['approved_glyph']['compiled_sha256'],
                          'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                          'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax],
                          'metrics': recipe['metrics'],
                          'min_component_distance_units': round(distance, 2),
                          'bi_shift_units_native': round(shift, 2),
                          'bar_start_under_horizontal_units_native': round(overlap, 2),
                          'components': [{k: p[k] for k in ('contours', 'source_bounds', 'bounds', 'transform')}
                                         for p in parts]}, ensure_ascii=False))
        if args.preview:
            preview(font0, font2, glyph, parts)
        if args.calibrate:
            calibrate(font0, font2, glyph, parts)


if __name__ == '__main__':
    main()
