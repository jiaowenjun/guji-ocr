#!/usr/bin/env python3
"""Rebuild U+E717 ⿱共巾 from complete small-font components.

Default checks the frozen recipe without writing a font. --write-recipe writes
the authoring JSON; production insertion uses guji_pua_patch.py. --preview renders
production bytes after insertion or an in-memory diagnostic font before it.
--calibrate records scan-distance controls. Neither option writes a font.

Second top-bottom composition of the series. The station paragraph and the draft
write the form as two real characters 共巾; the woodblock prints one glyph cell,
共 over 巾, both in the text and in the commentary of @602.

蛬 is ⿱共虫: its top half (c1 = 龷 with the 八 strokes fused to the long
horizontal, plus the counter c2) is the complete 共. 帣 is ⿱龹巾: its c1 is the
complete 巾. The donors' native positions do not compose directly (帣's 巾 is
twice as wide as the woodblock's and sits lower), so the 巾's box is measured
from the woodblock: 0.51 of the 龷 horizontal's width, centred under it, the
centre vertical meeting the long horizontal. Only the tip is lowered to the
standalone 巾's -126 so the glyph keeps the font's full height.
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
RECIPE = ROOT / 'tools/dataset/font-sources/e717-songti-v1.json'
SCAN = ROOT / 'tools/dataset/font-sources/e717-scan-original.png'
FIGURES = ROOT / 'docs/research/figures/e717'
CP = 0xE717
# Both donors live in the target font itself.
DONOR_INTERNAL = {
    '86EC': '6bcf10c244b63c08dd933a569331cee0785f9f26d416e03a4bd6137cb72bf9d1',  # 蛬
    '5E23': '064d0a365c0e82e7e92d098dad2c741482a1e97a79f582348078d8ca772a38a8',  # 帣
}
# 蛬's top reaches 852; a uniform 848/852 scale lands it on the anchor top.
TOP_SCALE = 848 / 852
# The 龷 horizontal of 蛬 c1, from the left serif tip (27,510) to the right one
# (1002,492); the 巾 is centred on it, as in the woodblock (519 against 518).
HORIZONTAL = (27.0, 1002.0)
# Woodblock @602 (text occurrence, same glyph as the crop): 巾 outer width 23 px
# against the 龷 horizontal's 45 px (47 against 93 in the crop) -> 0.51.
JIN_WIDTH_RATIO = 0.51
# The 巾's centre vertical meets the long horizontal, whose bottom edge is 490
# scaled to 487.7; the woodblock shows the same join (about one 0.5 px row).
JIN_TOP = 478.0
# The standalone 巾 U+5DFE ends its centre vertical at -126.
JIN_BOTTOM = -126.0
# 蛬 keeps 26 units (490 - 464) between 虫's vertical and the horizontal; the
# composition must stay strictly separated yet no farther than 40 units off it.
MIN_PART_GAP, MAX_PART_GAP = 2.0, 66.0


def verify_donors(font0):
    if font0['head'].unitsPerEm != 1024:
        raise ValueError('Expected a 1024-unit Songti font')
    cmap = font0.getBestCmap()
    for cp, expected in DONOR_INTERNAL.items():
        name = cmap[int(cp, 16)]
        if hashlib.sha256(font0['glyf'][name].compile(font0['glyf'])).hexdigest() != expected:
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


def _bottom_edge(rec, xq):
    """Lowest crossing of the outline with the vertical query line."""
    pts = _flat(rec)
    crossed = [y0 + (y1 - y0) * (xq - x0) / (x1 - x0)
               for (x0, y0), (x1, y1) in zip(pts, pts[1:])
               if x0 != x1 and (x0 - xq) * (x1 - xq) <= 0]
    if not crossed:
        raise ValueError('Stroke edge not found at the query line')
    return min(crossed)


def _distance(top_rec, bottom_rec):
    """Smallest point-to-segment distance between the two outlines. Straight
    edges are not subdivided by the flattener, so point-to-point would overstate."""
    a = np.array(_flat(top_rec)); b = np.array(_flat(bottom_rec))
    best = float('inf')
    for p, q in ((a, b), (b, a)):
        s, e = np.roll(q, 1, axis=0), q
        d = e - s
        t = np.clip(((p[:, None, :] - s[None, :, :]) * d[None, :, :]).sum(-1)
                    / np.maximum((d * d).sum(-1), 1e-12)[None, :], 0, 1)
        foot = s[None, :, :] + t[..., None] * d[None, :, :]
        best = min(best, float(np.sqrt(((p[:, None, :] - foot) ** 2).sum(-1)).min()))
    return best


def build(font0):
    verify_donors(font0)
    outlines_top, outlines_bottom = contours(font0, '蛬'), contours(font0, '帣')
    if len(outlines_top) != 5 or len(outlines_bottom) != 3:
        raise ValueError('Donor contour inventory changed')
    top_source, bottom_source = RecordingPen(), RecordingPen()
    for i in (1, 2):
        outlines_top[i].replay(top_source)
    outlines_bottom[1].replay(bottom_source)
    centre = (HORIZONTAL[0] + HORIZONTAL[1]) / 2 * TOP_SCALE
    half = JIN_WIDTH_RATIO * (HORIZONTAL[1] - HORIZONTAL[0]) * TOP_SCALE / 2
    plan = [
        ('蛬', font0, top_source, Transform(TOP_SCALE, 0, 0, TOP_SCALE, 0, 0),
         '上共（蛬的完整上半：龷连同撇点两笔＋字腔）', '#2563a6'),
        ('帣', font0, bottom_source, in_box(bottom_source, (centre - half, JIN_BOTTOM, centre + half, JIN_TOP)),
         '下巾（帣的完整下半：竖＋冂框）', '#258054'),
    ]
    parts, pen = [], TTGlyphPen(font0.getGlyphSet())
    for char, donor, source, transform, role, color in plan:
        if transform.xx * transform.yy - transform.xy * transform.yx <= 0:
            raise ValueError('Reflected source component')
        result = moved(source, transform)
        result.replay(pen)
        src, dst = SVGPathPen(None), SVGPathPen(None)
        source.replay(src)
        result.replay(dst)
        parts.append({
            'source_char': char, 'codepoint': f'U+{ord(char):X}',
            'source_font': 'guji-plane0.ttf', 'contours': [1, 2] if char == '蛬' else [1], 'role': role,
            'color': color, 'source_bounds': list(bbox(source)),
            'bounds': list(bbox(result)), 'transform': list(transform),
            'extraction': 'complete contours; one positive affine per component (top uniform scale, bottom fills the box measured on the woodblock); no trimming, mirroring, redrawing or union',
            'source_path': src.getCommands(), 'path': dst.getCommands(),
        })
    top, bottom = moved(top_source, Transform(*parts[0]['transform'])), moved(bottom_source, Transform(*parts[1]['transform']))
    # Clearance between the 巾's highest point (the serif tip of its centre
    # vertical) and the long horizontal's bottom edge above it.
    tip_x = Transform(*parts[1]['transform']).transformPoint((455.0, 409.0))[0]
    clearance = _bottom_edge(top, tip_x) - bbox(bottom)[3]
    distance = _distance(top, bottom)
    if not MIN_PART_GAP <= clearance <= MAX_PART_GAP:
        raise ValueError(f'Vertical clearance {clearance:.1f} outside [{MIN_PART_GAP}, {MAX_PART_GAP}]')
    if distance < MIN_PART_GAP:
        raise ValueError(f'Parts touch or overlap: {distance:.1f}')
    tb, bb = parts[0]['bounds'], parts[1]['bounds']
    if min(tb[2], bb[2]) - max(tb[0], bb[0]) <= 0:
        raise ValueError('Top and bottom do not overlap horizontally')
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    if abs(glyph.yMax - 848) > 0.5:
        raise ValueError('yMax must stay 848 to inherit the anchor vertical origin')
    return glyph, parts, (clearance, distance)


def make_recipe(font0):
    glyph, parts, (clearance, distance) = build(font0)
    x_min = int(round(glyph.xMin))
    return {
        'schema': 2, 'scheme': 'compose',
        'construction': 'top-component-of-u86ec-and-bottom-component-of-u5e23',
        'description': 'U+E717：康熙 @602 冪条「【周禮·天官】冪人掌〈共巾〉冪。【註】〈共巾〉可以覆物」的共上巾下合体字；仅小字，完整构形不得用共、巾两个字符或蛬、帣代替。',
        'units_per_em': 1024, 'font': 'guji-plane0.ttf',
        'generator': 'tools/dataset/guji_gong_jin_components.py',
        'scan_source': 'tools/dataset/font-sources/e717-scan-original.png',
        'descriptive_ids': '⿱共巾',
        'unicode_status': 'independent-codepoint-not-confirmed',
        'unicode_note': '本地 CHISE 快照（Basic＋Ext-B）无 ⿱共巾；所有 ⿱共X 编码字（巷 ⿱共巳、恭 ⿱共⺗、拲 ⿱共手、蛬 ⿱共虫、輂 ⿱共車、𢀼 ⿱共巴、𢁀 ⿱共包、𢙄 ⿱共心）都不配「巾」；同时含共、巾的只有左右结构 𢂔 U+22094 ⿰巾共。站方与草稿把这个字拆写成两个字符「共巾」（U+5171 U+5DFE，无括号），原刻正文与注文两处各占一个字格。',
        'donor_glyph_sha256': dict(DONOR_INTERNAL),
        'external_donors': [],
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
            'max_chamfer': 2.4,
            'min_part_gap_units': MIN_PART_GAP,
            'max_part_gap_units': MAX_PART_GAP,
            'measured_vertical_clearance_units': round(clearance, 2),
            'measured_min_part_distance_units': round(distance, 2),
            'donor_reference_clearance_units': 26.0,
            'note': 'Part-spacing gate: the 巾 must stay strictly separated from the 共 (>= 2 units everywhere) and its centre vertical within 40 units of the clearance 蛬 itself keeps between 虫\'s vertical and the long horizontal (26, see donor_reference_clearance_units); the composition sits at 9.7, i.e. the join the woodblock shows. Chamfer: the composition (2.150) beats every control; the nearest are 恭 (2.785, the same 共 over ⺗) and 蛬 (2.880, the same 共 over 虫), then the donors\' native positions composed without the measured box 3.050, 帣 with the wrong top 3.227, 巷 3.343, headword 冪 3.724, 拲 3.615, 輂 3.746, standalone 巾 5.042, bottom-only 5.442, standalone 共 5.923, top-only 5.997. Gate 2.4 sits between the composition and 恭. Exact donor provenance, frozen outline hash, part-spacing check and small-size rendering are mandatory independent checks.',
        },
        'note': 'Two complete native plane0 components, three contours, top-bottom. 共 = 蛬 c1/c2 (龷 with the 八 strokes fused to the long horizontal, plus the counter) under a uniform 848/852 scale; 巾 = 帣 c1 placed into the box measured on the woodblock (0.51 of the 龷 horizontal, centred under it, centre vertical at the long horizontal) with the tip lowered to -126. No standard codepoint or donor font is altered.',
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


def calibrate(font0, glyph, parts):
    """Record the scan metric's limits without changing production fonts."""
    from guji_pua_patch import norm_ink, chamfer
    top_tf, bottom_tf = Transform(*parts[0]['transform']), Transform(*parts[1]['transform'])
    _hijack(font0, 0xE702, glyph)
    _hijack(font0, 0x4EBA, _glyph(font0, [(_record(font0, '蛬', [1, 2]), top_tf)]))
    _hijack(font0, 0x4E00, _glyph(font0, [(_record(font0, '帣', [1]), bottom_tf)]))
    # The donors' own positions, composed without the woodblock-measured box.
    _hijack(font0, 0x4E01, _glyph(font0, [(_record(font0, '蛬', [1, 2]), top_tf), (_record(font0, '帣', [1]), Transform())]))
    blob = BytesIO()
    font0.save(blob)
    face = ImageFont.truetype(BytesIO(blob.getvalue()), 220)
    mask_path = ROOT/'tools/dataset/font-sources/e717-scan-mask.png'
    mask = norm_ink(np.asarray(Image.open(mask_path).convert('L')) < 128)
    scores = {}
    for label, cp in [('composition', 0xE702), ('top-only', 0x4EBA), ('bottom-only', 0x4E00),
                      ('native-donor-positions-rejected', 0x4E01),
                      ('蛬-same-top-wrong-bottom-虫', 0x86EC),
                      ('帣-same-bottom-wrong-top-龹', 0x5E23),
                      ('恭-⿱共⺗', 0x606D), ('巷-⿱共巳', 0x5DF7),
                      ('拲-⿱共手', 0x62F2), ('輂-⿱共車', 0x8F02),
                      ('共-standalone', 0x5171), ('巾-standalone', 0x5DFE),
                      ('headword-冪', 0x51AA)]:
        image = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(image).text((44, 44), chr(cp), font=face, fill=0)
        scores[label] = float(chamfer(norm_ink(np.asarray(image) < 128), mask))
    output = ROOT/'docs/research/evidence/e717/chamfer-calibration.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'method': 'norm_ink128 and PIL220 at (44,44), matching patcher; temporary diagnostic slots in memory only',
        'input': str(mask_path.relative_to(ROOT)),
        'input_sha256': hashlib.sha256(mask_path.read_bytes()).hexdigest(),
        'final_weak_regression_gate': 2.4, 'scores': scores,
        'glyph_sha256': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(),
        'decision': 'The composition (2.150) is the best of every control, which confirms both halves are present and placed like the woodblock; the nearest relatives are 恭 (2.785, the same 共 over ⺗) and 蛬 (2.880, the same 共 over 虫). Composing the donors at their native positions instead of the measured box scores 3.050, worse than 恭, which is why that layout was rejected. The woodblock strokes are bolder and its 冂 shorter than any affine of 帣\'s 巾 can be, so the residual is expected; identity rests on the user transcription, the woodblock stroke reading and the CHISE donor structures.',
    }, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps(scores, ensure_ascii=False))


def _record(font, char, indices):
    rec = RecordingPen()
    for i in indices:
        contours(font, char)[i].replay(rec)
    return rec


def preview(font0, glyph, parts):
    FIGURES.mkdir(parents=True, exist_ok=True)
    name = font0.getBestCmap().get(CP)
    if name is not None:
        if font0['glyf'][name].compile(font0['glyf']) != glyph.compile(font0['glyf']):
            raise ValueError('Production E717 differs from rebuilt composition')
        font_bytes = FONT0.read_bytes()
    else:
        _hijack(font0, CP, glyph)
        blob = BytesIO()
        font0.save(blob)
        font_bytes = blob.getvalue()
    face = ImageFont.truetype(BytesIO(font_bytes), 212)
    image = Image.new('RGB', (1080, 340), '#f8f6f1')
    draw = ImageDraw.Draw(image)
    for i, label in enumerate(['602 页原刻', 'U+86EC（取上半）', 'U+5E23（取下半）', '组合 U+E717']):
        draw.text((135+i*270, 28), label, font=label_font(19), fill='#222', anchor='mm')
    scan = Image.open(SCAN).convert('RGB')
    scan.thumbnail((242, 242))
    scan = scan.resize((round(scan.width*242/scan.height), 242))
    image.paste(scan, (14 + (242-scan.width)//2, 70))
    draw.text((405, 185), '蛬', font=face, fill='#222', anchor='mm')
    draw.text((675, 185), '帣', font=face, fill='#222', anchor='mm')
    draw.text((945, 185), chr(CP), font=face, fill='#222', anchor='mm')
    image.save(FIGURES/'result-comparison.png')
    small = Image.new('RGB', (1030, 400), '#f8f6f1')
    d = ImageDraw.Draw(small)
    d.text((25, 18), 'U+E717：16 / 24 / 32 / 48 px，横排与竖排', font=label_font(22), fill='#222')
    for i, size in enumerate([16, 24, 32, 48]):
        f = ImageFont.truetype(BytesIO(font_bytes), size)
        x = 25+i*235
        d.text((x, 67), f'{size}px', font=label_font(18), fill='#555')
        d.text((x, 108), '掌' + chr(CP) + '冪。', font=f, fill='#222')
        for j, c in enumerate('掌' + chr(CP) + '冪'):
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
    with TTFont(FONT0, recalcTimestamp=False) as font0:
        recipe = make_recipe(font0)
        if args.write_recipe:
            RECIPE.write_text(json.dumps(recipe, ensure_ascii=False, indent=2)+'\n')
        elif json.loads(RECIPE.read_text()) != recipe:
            raise SystemExit('Rebuilt recipe differs from frozen data')
        glyph, parts, (clearance, distance) = build(font0)
        print(json.dumps({'digest': recipe['approved_glyph']['compiled_sha256'],
                          'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                          'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax],
                          'metrics': recipe['metrics'],
                          'vertical_clearance_units': round(clearance, 2),
                          'min_part_distance_units': round(distance, 2),
                          'components': [{k: p[k] for k in ('contours', 'source_bounds', 'bounds', 'transform')}
                                         for p in parts]}, ensure_ascii=False))
        if args.preview:
            preview(font0, glyph, parts)
        if args.calibrate:
            calibrate(font0, glyph, parts)


if __name__ == '__main__':
    main()
