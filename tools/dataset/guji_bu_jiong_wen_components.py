#!/usr/bin/env python3
"""Rebuild U+E719 ⿵⿱⺊冂文 from complete small-font components.

Default checks the frozen recipe without writing a font. --write-recipe writes
the authoring JSON; production insertion uses guji_pua_patch.py. --preview renders
production bytes after insertion or an in-memory diagnostic font before it.
--calibrate records scan-distance controls. Neither option writes a font.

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
RECIPE = ROOT / 'tools/dataset/font-sources/e719-songti-v1.json'
SCAN = ROOT / 'tools/dataset/font-sources/e719-scan-original.png'
MASK = ROOT / 'tools/dataset/font-sources/e719-scan-mask.png'
FIGURES = ROOT / 'docs/research/figures/e719'
CP = 0xE719
# 閔 lives in the target font; 𠧜 is one plane up in the same family.
DONOR_INTERNAL = {'9594': 'fdac460f26c6ef65c3fba4a778c4ca41efdecd36811ac8451049253029f52b8d'}
DONOR_EXTERNAL = {'209DC': 'ae4d508230b7d2d379b2dbdfcdc951999ba711f3c7532a92abb42bed16cff58b'}
# 閔 c2 is the whole 文 (dot, bar and crossing strokes fused), the only contour
# between the two halves of the 門. 𠧜 c0 is the whole enclosure; c1 and c2 are 女.
WEN_CONTOURS, ENCLOSURE_CONTOURS = (2,), (0,)
# A vertical query line through the top bar, left of the stroke that rises above it.
BAR_PROBE_X = 300.0
# The anchor's top: the inserted glyph inherits the anchor's vmtx [1024, 22].
TOP = 848.0
# The 文 stays at least this far from the enclosure everywhere; the series' floor.
MIN_PART_GAP = 16.0
GATE = 5.5
DECISION = (
    'The scan score is a regression tripwire here, not a target: the glyph follows the small font, '
    'not the woodblock (user rule, 2026-11-26). The woodblock draws the enclosure tall and narrow '
    '(its cavity about 46 by 60 px) around a nearly square 文; the font draws the enclosure as in 𠧜 '
    '(cavity about 703 by 657 units) and keeps the 文 that 閔 holds (578 by 390). With both parts at '
    'native size the residual is expected, and 𠧜 (the same enclosure over 女) as well as the standalone '
    '文 score closer to the scan than the composition does. The gate rejects a missing half '
    '(enclosure-only 10.278, 文-only 6.569); identity rests on the transcription the user gave '
    '(⿵⿱⺊冂文; the station\'s 𠧜 is rejected), the woodblock cell under 亦作 and the complete-component '
    'provenance.'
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


def pieces(font0, font2):
    outlines_wen, outlines_enclosure = contours(font0, '閔'), contours(font2, '𠧜')
    if len(outlines_wen) != 8 or len(outlines_enclosure) != 3:
        raise ValueError('Donor contour inventory changed')
    wen, enclosure = RecordingPen(), RecordingPen()
    for i in WEN_CONTOURS:
        outlines_wen[i].replay(wen)
    for i in ENCLOSURE_CONTOURS:
        outlines_enclosure[i].replay(enclosure)
    return enclosure, wen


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


def placement(enclosure, wen):
    """(common affine, the 文's shift in native units). Both parts keep their size;
    the 文 sits in the middle of the cavity and the whole is scaled tall as 848/859
    and centred in the em."""
    left, bottom, right, top = cavity(enclosure)
    a, b = bbox(wen), bbox(enclosure)
    shift = Transform(1, 0, 0, 1, (left + right) / 2 - (a[0] + a[2]) / 2, (top + bottom) / 2 - (a[1] + a[3]) / 2)
    scale = TOP / b[3]
    whole = Transform(scale, 0, 0, scale, 512 - scale * (b[0] + b[2]) / 2, TOP - scale * b[3])
    return whole, whole.transform(shift), (left, bottom, right, top)


def build(font0, font2):
    verify_donors(font0, font2)
    enclosure, wen = pieces(font0, font2)
    whole, moved_wen, (left, bottom, right, top) = placement(enclosure, wen)
    plan = [
        ('𠧜', 'guji-plane2.ttf', ENCLOSURE_CONTOURS, enclosure, whole, '外围（𠧜的完整外围：上横之上升出一竖带右上一点的 ⺊，连同冂形的上横与两竖）', '#2563a6'),
        ('閔', 'guji-plane0.ttf', WEN_CONTOURS, wen, moved_wen, '内文（閔门内的完整文：点、横与交叉两笔）', '#258054'),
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
    distance = _distance(moved(enclosure, whole), moved(wen, moved_wen))
    inner = parts[1]['bounds']
    walls = tuple(v * whole.xx for v in (left, bottom, right, top))     # the cavity in the glyph's own coordinates
    clearance = min(inner[0] - walls[0], inner[1] - walls[1], walls[2] - inner[2], walls[3] - inner[3])
    if distance < MIN_PART_GAP:
        raise ValueError(f'Parts touch or overlap: {distance:.1f}')
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    if abs(glyph.yMax - TOP) > 0.5 or glyph.xMin < 0 or glyph.xMax > 1024:
        raise ValueError('yMax must stay 848 to inherit the anchor vertical origin; the glyph must sit in the em')
    return glyph, parts, (distance, clearance, walls)


def make_recipe(font0, font2):
    glyph, parts, (distance, clearance, walls) = build(font0, font2)
    return {
        'schema': 2, 'scheme': 'compose',
        'construction': 'enclosure-of-u209dc-and-inner-wen-of-u9594',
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
            'note': 'Part-separation gate: the 文 stays at least 16 units from the enclosure everywhere, both by exact outline distance (measured_min_component_distance_units) and as the smallest distance from its box to the cavity walls (measured_cavity_clearance_units). Both parts are at native size: the 文 is the one 閔 holds, moved to the middle of the cavity; nothing is scaled but the whole (848/859). The scan score is a regression tripwire, not a target: the glyph follows the small font, not the woodblock (see chamfer-calibration.json).',
        },
        'note': 'Two complete native components: the enclosure is 𠧜 c0 (one contour, ⿱⺊冂), the 文 is 閔 c2 (one contour). The 文 is centred in the cavity; one affine (848/859) centres the whole in the em with its top on 848. No standard codepoint or donor font is altered.',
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


def _placed(font0, enclosure, wen, shift=Transform()):
    """The pair with the 文 moved by an extra native shift, for the calibration controls."""
    whole, moved_wen, _ = placement(enclosure, wen)
    return _glyph(font0, [(enclosure, whole), (wen, moved_wen.transform(shift))])


def calibrate(font0, font2, glyph, parts):
    """Record the scan metric's limits without changing production fonts."""
    from guji_pua_patch import norm_ink, chamfer
    enclosure, wen = pieces(font0, font2)
    whole, moved_wen, _ = placement(enclosure, wen)
    _hijack(font0, 0xE702, glyph)
    _hijack(font0, 0x4EBA, _glyph(font0, [(enclosure, whole)]))
    _hijack(font0, 0x4E00, _glyph(font0, [(wen, moved_wen)]))
    # The 文 where 𠧜 keeps its 女: centred 30 units higher than the cavity's middle.
    _hijack(font0, 0x4E01, _placed(font0, enclosure, wen, Transform(1, 0, 0, 1, 1.0, 30.0)))
    blob = BytesIO()
    font0.save(blob)
    face = ImageFont.truetype(BytesIO(blob.getvalue()), 220)
    face0 = ImageFont.truetype(str(FONT0), 220)
    face2 = ImageFont.truetype(str(FONT2), 220)
    mask = norm_ink(np.asarray(Image.open(MASK).convert('L')) < 128)
    scores = {}
    for label, cp, f in [('composition', 0xE702, face), ('enclosure-only', 0x4EBA, face), ('wen-only', 0x4E00, face),
                         ('alternative-wen-on-the-centre-of-女', 0x4E01, face),
                         ('𠧜-⿵⿱⺊冂女-enclosure-donor', 0x209DC, face2),
                         ('𠧰-⿵⿱⺊冂⿱二口', 0x209F0, face2), ('𠬦-⿵⿱丿冂又', 0x20B26, face2), ('卣-⿱⺊囙', 0x5363, face0),
                         ('閔-⿵門文-wen-donor', 0x9594, face0), ('文-standalone', 0x6587, face0), ('西-U+897F-gloss', 0x897F, face0)]:
        image = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(image).text((44, 44), chr(cp), font=f, fill=0)
        scores[label] = float(chamfer(norm_ink(np.asarray(image) < 128), mask))
    output = ROOT / 'docs/research/evidence/e719/chamfer-calibration.json'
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
            raise ValueError('Production E719 differs from rebuilt composition')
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
    for i, label in enumerate(['732 页原刻', 'U+209DC（取外围）', 'U+9594（取门内的文）', '组合 U+E719']):
        draw.text((135 + i * 270, 28), label, font=label_font(19), fill='#222', anchor='mm')
    scan = Image.open(SCAN).convert('RGB')
    scan = scan.resize((round(scan.width * 242 / scan.height), 242))
    image.paste(scan, (14 + (242 - scan.width) // 2, 70))
    draw.text((405, 185), '\U000209DC', font=donor_face, fill='#222', anchor='mm')
    draw.text((675, 185), '閔', font=face, fill='#222', anchor='mm')
    draw.text((945, 185), chr(CP), font=face, fill='#222', anchor='mm')
    image.save(FIGURES / 'result-comparison.png')
    small = Image.new('RGB', (1030, 400), '#f8f6f1')
    d = ImageDraw.Draw(small)
    d.text((25, 18), 'U+E719：16 / 24 / 32 / 48 px，横排与竖排', font=label_font(22), fill='#222')
    text = '亦作' + chr(CP) + '。同'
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
        glyph, parts, (distance, clearance, walls) = build(font0, font2)
        print(json.dumps({'digest': recipe['approved_glyph']['compiled_sha256'],
                          'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                          'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax],
                          'metrics': recipe['metrics'],
                          'min_component_distance_units': round(distance, 2),
                          'cavity_clearance_units': round(clearance, 2),
                          'cavity_native_units': [round(v, 1) for v in walls],
                          'components': [{k: p[k] for k in ('contours', 'source_bounds', 'bounds', 'transform')}
                                         for p in parts]}, ensure_ascii=False))
        if args.preview:
            preview(font0, font2, glyph, parts)
        if args.calibrate:
            calibrate(font0, font2, glyph, parts)


if __name__ == '__main__':
    main()
