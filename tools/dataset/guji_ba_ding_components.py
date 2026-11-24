#!/usr/bin/env python3
"""Rebuild U+E716 ⿱丷丁 from complete small-font components.

Default checks the frozen recipe without writing a font. --write-recipe writes
the authoring JSON; production insertion uses guji_pua_patch.py. --preview renders
production bytes after insertion or an in-memory diagnostic font before it.
--calibrate records scan-distance controls. Neither option writes a font.

First top-bottom composition of this series. The station paragraph writes
〈丷下丅〉 (丷 U+4E37 above 丅 U+4E05, no hook) while the woodblock shows a 丁
with a small hook; the user judged the station form a mis-transcription.

Layout follows 𠔃 itself: the 丷 keeps 𠔃's native size and place (plus a 1.7%
uniform scale so the glyph top lands on 848), and the 丁 from 艼 fills the box
that 丂 occupies in 𠔃. Measured part spacing then matches 𠔃's own (right-stroke
tip to horizontal ~8 units vs 9 in 𠔃; left dot ~24 vs 29).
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

from guji_songti_components import bbox, contours, in_box, moved

ROOT = Path(__file__).resolve().parents[2]
FONT0 = ROOT / 'guji-preview-grid/public/fonts/guji-plane0.ttf'
FONT2 = ROOT / 'guji-preview-grid/public/fonts/guji-plane2.ttf'
RECIPE = ROOT / 'tools/dataset/font-sources/e716-songti-v1.json'
SCAN = ROOT / 'tools/dataset/font-sources/e716-scan-original.png'
FIGURES = ROOT / 'docs/research/figures/e716'
CP = 0xE716
# Bottom donor lives in the target font; top donor is external (plane2).
DONOR_INTERNAL = {'827C': 'dc9529f19c8a39f349a9c309153840f347c2abe680315df5e043a63d2170f251'}   # 艼
DONOR_EXTERNAL = {'20503': '20c7b616a5bab430fd9362a5fd8b3e2cdf4d9687c6b0ff4b6dbf7a1d1fa4aa09'}  # 𠔃
# 𠔃's top reaches 834; a uniform 848/834 scale lands it on the anchor top.
TOP_SCALE = 848 / 834
# 𠔃's 丂 spans [24,-120,999.6,623]; the 丁 takes that lower half, with the
# horizontal kept within x 24..1000 and the foot at -125 like the 平/兮 siblings.
DING_TARGET = (24.0, -125.0, 1000.0, 633.0)
# 𠔃 keeps its 丷 9 units (right stroke) / 29 units (left dot) above the horizontal;
# the composition must stay strictly separated yet no farther than 40 units off.
MIN_PART_GAP, MAX_PART_GAP = 2.0, 40.0


def verify_donors(font0, font2):
    if font0['head'].unitsPerEm != 1024 or font2['head'].unitsPerEm != 1024:
        raise ValueError('Expected 1024-unit Songti fonts')
    for font, hashes in ((font0, DONOR_INTERNAL), (font2, DONOR_EXTERNAL)):
        cmap = font.getBestCmap()
        for cp, expected in hashes.items():
            name = cmap[int(cp, 16)]
            if hashlib.sha256(font['glyf'][name].compile(font['glyf'])).hexdigest() != expected:
                raise ValueError(f'Donor U+{cp} changed; review the source contours')


class _FlattenPen(BasePen):
    """Exact-geometry sampler: quadratics/cubics become short polylines so a
    vertical query line can be intersected without a rasteriser."""
    def __init__(self, steps=24):
        super().__init__(None)
        self.pts, self.steps, self.cur = [], steps, None

    def _moveTo(self, p):
        self.pts.append(p)
        self.cur = p

    def _lineTo(self, p):
        self.pts.append(p)
        self.cur = p

    def _curveToOne(self, p1, p2, p3):
        p0 = self.cur
        for i in range(1, self.steps + 1):
            t = i / self.steps
            m = 1 - t
            self.pts.append((m*m*m*p0[0] + 3*m*m*t*p1[0] + 3*m*t*t*p2[0] + t*t*t*p3[0],
                             m*m*m*p0[1] + 3*m*m*t*p1[1] + 3*m*t*t*p2[1] + t*t*t*p3[1]))
        self.cur = p3


def _flat(rec):
    pen = _FlattenPen()
    rec.replay(pen)
    return pen.pts


def _part_gap(top_rec, bottom_rec):
    """(right-stroke gap, left-dot gap): vertical distance from the lowest tip
    of each 丷 stroke to the flat top edge of the horizontal stroke. The edge is
    queried at 20% of the width, clear of the raised serif at the left end."""
    top = _flat(top_rec)
    bottom = _flat(bottom_rec)
    bx = bbox(bottom_rec)
    xq = bx[0] + 0.20 * (bx[2] - bx[0])
    # Straight edges are not subdivided by the flattener, so intersect every
    # polyline segment with the vertical query line.
    crossed = [y0 + (y1 - y0) * (xq - x0) / (x1 - x0)
               for (x0, y0), (x1, y1) in zip(bottom, bottom[1:])
               if x0 != x1 and (x0 - xq) * (x1 - xq) <= 0]
    if not crossed:
        raise ValueError('Horizontal stroke not found at the query line')
    edge = max(crossed)
    mid = (bx[0] + bx[2]) / 2
    return (min(y for x, y in top if x >= mid) - edge,
            min(y for x, y in top if x < mid) - edge)


def build(font0, font2):
    verify_donors(font0, font2)
    parts, pen = [], TTGlyphPen(font0.getGlyphSet())
    plan = [
        ('𠔃', font2, [1, 2], Transform(TOP_SCALE, 0, 0, TOP_SCALE, 0, 0), 'guji-plane2.ttf',
         '上丷（𠔃的完整上半：左点＋右撇）', '#2563a6'),
        ('艼', font0, [0], None, 'guji-plane0.ttf',
         '下丁（艼的完整下半：横＋竖钩）', '#258054'),
    ]
    for char, donor, indices, transform, source_font, role, color in plan:
        source = RecordingPen()
        outlines = contours(donor, char)
        if len(outlines) != (3 if char == '𠔃' else 2):
            raise ValueError('Donor contour inventory changed')
        for i in indices:
            outlines[i].replay(source)
        if transform is None:
            transform = in_box(source, DING_TARGET)
        if transform.xx * transform.yy - transform.xy * transform.yx <= 0:
            raise ValueError('Reflected source component')
        result = moved(source, transform)
        result.replay(pen)
        src, dst = SVGPathPen(None), SVGPathPen(None)
        source.replay(src)
        result.replay(dst)
        parts.append({
            'source_char': char, 'codepoint': f'U+{ord(char):X}',
            'source_font': source_font, 'contours': indices, 'role': role,
            'color': color, 'source_bounds': list(bbox(source)),
            'bounds': list(bbox(result)), 'transform': list(transform),
            'extraction': 'complete contours; one positive affine per component (top uniform scale, bottom fills the 丂 box); no trimming, mirroring, redrawing or union',
            'source_path': src.getCommands(), 'path': dst.getCommands(),
        })
    gap, dot_gap = _part_gap(moved(_record(font2, '𠔃', [1, 2]), Transform(*parts[0]['transform'])),
                             moved(_record(font0, '艼', [0]), Transform(*parts[1]['transform'])))
    for label, value in (('right-stroke gap', gap), ('left-dot gap', dot_gap)):
        if not MIN_PART_GAP <= value <= MAX_PART_GAP:
            raise ValueError(f'Part gap {label} {value:.1f} outside [{MIN_PART_GAP}, {MAX_PART_GAP}]')
    # The donor's own spacing, scaled like the top part, is the reference the
    # composition is meant to reproduce.
    native = tuple(v * TOP_SCALE for v in _part_gap(_record(font2, '𠔃', [1, 2]), _record(font2, '𠔃', [0])))
    tb, bb = parts[0]['bounds'], parts[1]['bounds']
    if min(tb[2], bb[2]) - max(tb[0], bb[0]) <= 0:
        raise ValueError('Top and bottom do not overlap horizontally')
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    if abs(glyph.yMax - 848) > 0.5:
        raise ValueError('yMax must stay 848 to inherit the anchor vertical origin')
    return glyph, parts, (gap, dot_gap), native


def _record(font, char, indices):
    rec = RecordingPen()
    for i in indices:
        contours(font, char)[i].replay(rec)
    return rec


def make_recipe(font0, font2):
    glyph, parts, (gap, dot_gap), native = build(font0, font2)
    x_min = int(round(glyph.xMin))
    return {
        'schema': 2, 'scheme': 'compose',
        'construction': 'top-component-of-u20503-and-bottom-component-of-u827c',
        'description': 'U+E716：康熙 @582 兮条「【韻會】歐陽氏曰：俗作〈丷丁〉」的俗作形；仅小字，完整构形不得用兮、𠔃、艼或无钩的「丷下丅」代替。',
        'units_per_em': 1024, 'font': 'guji-plane0.ttf',
        'generator': 'tools/dataset/guji_ba_ding_components.py',
        'scan_source': 'tools/dataset/font-sources/e716-scan-original.png',
        'descriptive_ids': '⿱丷丁',
        'unicode_status': 'independent-codepoint-not-confirmed',
        'unicode_note': '本地 CHISE 快照（Basic＋Ext-B）无 ⿱丷丁；所有 ⿱丷X 编码字（𠔃 ⿱丷丂、𢆉 ⿱丷干、弚 ⿱丷弔 等）都不配「丁」。站方段落写作〈丷下丅〉（丷 U+4E37 上 丅 U+4E05，无钩），用户依原图判定为误写，木刻竖笔末端有钩，实为 ⿱丷丁。',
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
        'metrics': {'hmtx': [1024, x_min], 'vmtx': [1024, 22]},
        'verification': {
            'max_chamfer': 2.6,
            'min_part_gap_units': MIN_PART_GAP,
            'max_part_gap_units': MAX_PART_GAP,
            'measured_part_gap_units': round(gap, 2),
            'measured_left_dot_gap_units': round(dot_gap, 2),
            'donor_reference_gaps_units': {'right_stroke': round(native[0], 2), 'left_dot': round(native[1], 2)},
            'note': 'Part-spacing gate: the 丷 must stay strictly above the horizontal (>= 2 units) yet within 40 units of it, which brackets the spacing 𠔃 itself uses (see donor_reference_gaps_units). Chamfer: the composition (2.046) beats every control; the nearest is the encoded relative 亇 U+4E87 (3.050, a single top stroke instead of 丷), then 𢆉 (3.760), 艼 with the wrong top (4.642), bottom-only 5.829, 丁 standalone 6.285, 平 6.367, 𠔃 with the same top but 丂 below 7.082, headword 兮 8.318, top-only 21.584. Gate 2.6 sits between the composition and 亇. Exact donor provenance, frozen outline hash, part-spacing check and small-size rendering are mandatory independent checks.',
        },
        'note': 'Two complete native components, three contours, top-bottom. 丷 = 𠔃 c1/c2 (plane2) under a uniform 848/834 scale; 丁 = 艼 c0 (plane0) placed into the box 丂 occupies in 𠔃. No standard codepoint or donor font is altered.',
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


def calibrate(font0, font2, glyph, parts):
    """Record the scan metric's limits without changing production fonts."""
    from guji_pua_patch import norm_ink, chamfer
    top_tf, bottom_tf = Transform(*parts[0]['transform']), Transform(*parts[1]['transform'])
    _hijack(font0, 0xE702, glyph)
    _hijack(font0, 0x4EBA, _glyph(font0, [(_record(font2, '𠔃', [1, 2]), top_tf)]))
    _hijack(font0, 0x4E00, _glyph(font0, [(_record(font0, '艼', [0]), bottom_tf)]))
    blob = BytesIO()
    font0.save(blob)
    face = ImageFont.truetype(BytesIO(blob.getvalue()), 220)
    donor_face = ImageFont.truetype(str(FONT2), 220)
    mask_path = ROOT/'tools/dataset/font-sources/e716-scan-mask.png'
    mask = norm_ink(np.asarray(Image.open(mask_path).convert('L')) < 128)
    scores = {}
    for label, cp, f in [('composition', 0xE702, face), ('top-only', 0x4EBA, face),
                         ('bottom-only', 0x4E00, face),
                         ('𠔃-same-top-wrong-bottom', 0x20503, donor_face),
                         ('艼-wrong-top', 0x827C, face), ('丁-standalone', 0x4E01, face),
                         ('sibling-平', 0x5E73, face), ('headword-兮', 0x516E, face),
                         # Nearest encoded relatives found by the shape search.
                         ('亇-nearest-encoded-single-top-stroke', 0x4E87, face),
                         ('𢆉-⿱丷干-plane2', 0x22189, donor_face)]:
        image = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(image).text((44, 44), chr(cp), font=f, fill=0)
        scores[label] = float(chamfer(norm_ink(np.asarray(image) < 128), mask))
    output = ROOT/'docs/research/evidence/e716/chamfer-calibration.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'method': 'norm_ink128 and PIL220 at (44,44), matching patcher; temporary diagnostic slots in memory only',
        'input': str(mask_path.relative_to(ROOT)),
        'input_sha256': hashlib.sha256(mask_path.read_bytes()).hexdigest(),
        'final_weak_regression_gate': 2.6, 'scores': scores,
        'glyph_sha256': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(),
        'decision': 'The composition (2.046) is the best of every control, which confirms both halves are present and placed like the woodblock; the nearest encoded relative is 亇 U+4E87 (3.050), which has a single top stroke where the woodblock shows two (丷). The hook itself is a small feature at this resolution and no encoded glyph carries a hook-less 丷-over-vertical form, so the scan metric cannot arbitrate the hook; identity rests on the user transcription and the woodblock stroke reading.',
    }, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps(scores, ensure_ascii=False))


def preview(font0, font2, glyph, parts):
    FIGURES.mkdir(parents=True, exist_ok=True)
    name = font0.getBestCmap().get(CP)
    if name is not None:
        if font0['glyf'][name].compile(font0['glyf']) != glyph.compile(font0['glyf']):
            raise ValueError('Production E716 differs from rebuilt composition')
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
    for i, label in enumerate(['582 页原刻', 'U+20503（取上半）', 'U+827C（取下半）', '组合 U+E716']):
        draw.text((135+i*270, 28), label, font=label_font(19), fill='#222', anchor='mm')
    scan = Image.open(SCAN).convert('RGB')
    scan.thumbnail((242, 242))
    scan = scan.resize((round(scan.width*242/scan.height), 242))
    image.paste(scan, (14 + (242-scan.width)//2, 70))
    draw.text((405, 185), '𠔃', font=donor_face, fill='#222', anchor='mm')
    draw.text((675, 185), '艼', font=face, fill='#222', anchor='mm')
    draw.text((945, 185), chr(CP), font=face, fill='#222', anchor='mm')
    image.save(FIGURES/'result-comparison.png')
    small = Image.new('RGB', (1030, 400), '#f8f6f1')
    d = ImageDraw.Draw(small)
    d.text((25, 18), 'U+E716：16 / 24 / 32 / 48 px，横排与竖排', font=label_font(22), fill='#222')
    for i, size in enumerate([16, 24, 32, 48]):
        f = ImageFont.truetype(BytesIO(font_bytes), size)
        x = 25+i*235
        d.text((x, 67), f'{size}px', font=label_font(18), fill='#555')
        d.text((x, 108), '俗作' + chr(CP) + '。', font=f, fill='#222')
        for j, c in enumerate('作' + chr(CP) + '。'):
            d.text((x+55, 185+j*size), c, font=f, fill='#222')
    small.save(FIGURES/'small-text-context.png')
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><g transform="matrix(1 0 0 -1 0 870)">'
    svg += ''.join(f'<path d="{p["path"]}" fill="{p["color"]}"/>' for p in parts)
    (FIGURES/'components.svg').write_text(svg+'</g></svg>\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write-recipe', action='store_true')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--calibrate', action='store_true')
    args = parser.parse_args()
    with TTFont(FONT0, recalcTimestamp=False) as font0, TTFont(FONT2, recalcTimestamp=False) as font2:
        recipe = make_recipe(font0, font2)
        if args.write_recipe:
            RECIPE.write_text(json.dumps(recipe, ensure_ascii=False, indent=2)+'\n')
        elif json.loads(RECIPE.read_text()) != recipe:
            raise SystemExit('Rebuilt recipe differs from frozen data')
        glyph, parts, (gap, dot_gap), native = build(font0, font2)
        print(json.dumps({'digest': recipe['approved_glyph']['compiled_sha256'],
                          'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                          'metrics': recipe['metrics'], 'part_gap_units': round(gap, 2), 'left_dot_gap_units': round(dot_gap, 2), 'donor_reference_gaps_units': [round(native[0], 2), round(native[1], 2)],
                          'components': [{k: p[k] for k in ('contours', 'source_bounds', 'bounds', 'transform')}
                                         for p in parts]}, ensure_ascii=False))
        if args.preview:
            preview(font0, font2, glyph, parts)
        if args.calibrate:
            calibrate(font0, font2, glyph, parts)


if __name__ == '__main__':
    main()
