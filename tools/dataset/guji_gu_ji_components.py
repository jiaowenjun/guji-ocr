#!/usr/bin/env python3
"""Rebuild U+E714 ⿰谷几 from complete small-font components.

Default checks the frozen recipe without writing a font. --write-recipe writes
the authoring JSON; production insertion uses guji_pua_patch.py. --preview renders
production bytes after insertion or an in-memory diagnostic font before it.
--calibrate records scan-distance controls. Neither option writes a font.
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

from guji_songti_components import bbox, contours, in_box, moved

ROOT = Path(__file__).resolve().parents[2]
FONT0 = ROOT / 'guji-preview-grid/public/fonts/guji-plane0.ttf'
FONT2 = ROOT / 'guji-preview-grid/public/fonts/guji-plane2.ttf'
RECIPE = ROOT / 'tools/dataset/font-sources/e714-songti-v1.json'
SCAN = ROOT / 'tools/dataset/font-sources/e714-scan-original.png'
FIGURES = ROOT / 'docs/research/figures/e714'
# Both donors are external (plane2), like E712.
DONOR_EXTERNAL = {
    '27BAD': '0707fe40bf6d238dec50d2653ec1b79ff64d8b09d8c03e4b462bc4dee69033af',  # 𧮭
    '20646': 'b2eb1cddde8298239dc5888d5d17f2b1fea2cc01b268cbc2c3e3913df4f35403',  # 𠙆
}
# 谷 fits the left zone with its native proportions stretched to the anchor
# band; 几 fits the right zone. Both bands are [-127, 848].
GU_TARGET = (25.0, -127.0, 470.0, 848.0)
JI_TARGET = (486.0, -127.0, 1010.0, 848.0)


def verify_donors(font2):
    if font2['head'].unitsPerEm != 1024:
        raise ValueError('Expected 1024-unit Songti fonts')
    cmap = font2.getBestCmap()
    for cp, expected in DONOR_EXTERNAL.items():
        name = cmap[int(cp, 16)]
        if hashlib.sha256(font2['glyf'][name].compile(font2['glyf'])).hexdigest() != expected:
            raise ValueError(f'Donor U+{cp} changed; review the source contours')


def build(font0, font2):
    verify_donors(font2)
    parts, pen = [], TTGlyphPen(font0.getGlyphSet())
    plan = [
        ('𧮭', [1, 2, 3, 4, 5], GU_TARGET, '左谷（𧮭的完整左半：八头＋口中底）', '#2563a6'),
        ('𠙆', [0], JI_TARGET, '右几（𠙆的完整右半）', '#258054'),
    ]
    for char, indices, target, role, color in plan:
        source = RecordingPen()
        outlines = contours(font2, char)
        if len(outlines) != (6 if char == '𧮭' else 4):
            raise ValueError('Donor contour inventory changed')
        for i in indices:
            outlines[i].replay(source)
        transform = in_box(source, target)
        if transform.xx * transform.yy - transform.xy * transform.yx <= 0:
            raise ValueError('Reflected source component')
        result = moved(source, transform)
        result.replay(pen)
        src, dst = SVGPathPen(None), SVGPathPen(None)
        source.replay(src)
        result.replay(dst)
        parts.append({
            'source_char': char, 'codepoint': f'U+{ord(char):X}',
            'source_font': 'guji-plane2.ttf', 'contours': indices, 'role': role,
            'color': color, 'source_bounds': list(bbox(source)),
            'bounds': list(bbox(result)), 'transform': list(transform),
            'extraction': 'complete contours; one positive affine per component; no trimming, mirroring, redrawing or union',
            'source_path': src.getCommands(), 'path': dst.getCommands(),
        })
    gap = parts[1]['bounds'][0] - parts[0]['bounds'][2]
    if gap < 16:
        raise ValueError('Insufficient component separation')
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    if glyph.yMax != 848:
        raise ValueError('yMax must stay 848 to inherit the anchor vertical origin')
    return glyph, parts


def make_recipe(font0, font2):
    glyph, parts = build(font0, font2)
    return {
        'schema': 2, 'scheme': 'compose',
        'construction': 'left-component-of-u27bad-and-right-component-of-u20646',
        'description': 'U+E714：康熙 @463 𠈻条「與𠠶𤸁〈谷几〉極劇字別義通」；仅小字，完整构形不得用𧮭或𠙆代替。',
        'units_per_em': 1024, 'font': 'guji-plane0.ttf',
        'generator': 'tools/dataset/guji_gu_ji_components.py',
        'scan_source': 'tools/dataset/font-sources/e714-scan-original.png',
        'descriptive_ids': '⿰谷几',
        'unicode_status': 'independent-codepoint-not-confirmed',
        'unicode_note': 'CHISE 无 ⿰谷几 已编码字。站方段落与金标均以真实字符〈谷几〉描述式转写（谷几皆 BMP 常规字，pua_other=[]）。',
        'donor_glyph_sha256': {},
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
        'metrics': {'hmtx': [1024, glyph.xMin], 'vmtx': [1024, 870 - glyph.yMax]},
        'verification': {
            'max_chamfer': 6.0,
            'min_component_gap_units': 16,
            'note': 'Weak regression gate: the donor characters 𧮭 (3.975) and 𠙆 (3.424) both score better than the composition (5.090) because the scan resembles those full characters more closely — the metric cannot arbitrate identity here (left-only 6.771 / right-only 7.289 are the only rejected class). Identity rests on the site paragraph 〈谷几〉, the user transcription and complete-component provenance. Exact donor provenance, frozen outline hash, non-overlap and small-size rendering are mandatory independent checks.',
        },
        'note': 'Two complete native plane2 components, six contours (E712-style double external donor). 谷 from 𧮭 c1-5, 几 from 𠙆 c0. Both transformed into the family band [-127,848]. No standard codepoint or donor font is altered.',
    }


def label_font(size):
    for path in ('/System/Library/Fonts/PingFang.ttc',
                 '/System/Library/Fonts/Supplemental/Arial Unicode.ttf'):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _hijack(font, cp, item):
    name = font.getBestCmap().get(cp) or f'uni{cp:04X}'
    len(font['hmtx'].metrics)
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
        anchor = font.getBestCmap().get(0x343A)
        if anchor:
            font['vmtx'][name] = font['vmtx'][anchor]


def calibrate(font0, font2, glyph):
    """Record the scan metric's limits without changing production fonts."""
    from guji_pua_patch import norm_ink, chamfer
    left_pen, right_pen = TTGlyphPen(font0.getGlyphSet()), TTGlyphPen(font0.getGlyphSet())
    for i in [1, 2, 3, 4, 5]:
        contours(font2, '𧮭')[i].replay(left_pen)
    contours(font2, '𠙆')[0].replay(right_pen)
    left_item, right_item = left_pen.glyph(), right_pen.glyph()
    for it in (left_item, right_item):
        it.recalcBounds(font0['glyf'])
    _hijack(font0, 0xE702, glyph)
    _hijack(font0, 0x8C37, left_item)
    _hijack(font0, 0x4E00, right_item)
    blob = BytesIO()
    font0.save(blob)
    face = ImageFont.truetype(BytesIO(blob.getvalue()), 220)
    donor_face = ImageFont.truetype(str(FONT2), 220)
    mask_path = ROOT/'tools/dataset/font-sources/e714-scan-mask.png'
    mask = norm_ink(np.asarray(Image.open(mask_path).convert('L')) < 128)
    scores = {}
    for label, cp, f in ([('composition', 0xE702, face), ('left-only', 0x8C37, face),
                          ('right-only', 0x4E00, face)]
                         + [('wrong-欠-𧮭', 0x27BAD, donor_face), ('wrong-𠙆-whole', 0x20646, donor_face)]):
        image = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(image).text((44, 44), chr(cp), font=f, fill=0)
        scores[label] = float(chamfer(norm_ink(np.asarray(image) < 128), mask))
    output = ROOT/'docs/research/evidence/e714/chamfer-calibration.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'method': 'norm_ink128 and PIL220 at (44,44), matching patcher; temporary diagnostic slots in memory only',
        'input': str(mask_path.relative_to(ROOT)),
        'input_sha256': hashlib.sha256(mask_path.read_bytes()).hexdigest(),
        'provisional_gate': 4.0, 'scores': scores,
        'glyph_sha256': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(),
        'decision': 'Controls include the donor 𧮭 (⿰谷欠, wrong right) and 𠙆 whole (wrong left composition). Identity rests on the site paragraph 〈谷几〉, the user transcription and complete-component provenance.',
    }, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps(scores, ensure_ascii=False))


def preview(font0, glyph, parts):
    FIGURES.mkdir(parents=True, exist_ok=True)
    name = font0.getBestCmap().get(0xE714)
    if name is not None:
        if font0['glyf'][name].compile(font0['glyf']) != glyph.compile(font0['glyf']):
            raise ValueError('Production E714 differs from rebuilt composition')
        font_bytes = FONT0.read_bytes()
    else:
        name = 'uniE714'
        _hijack(font0, 0xE714, glyph)
        blob = BytesIO()
        font0.save(blob)
        font_bytes = blob.getvalue()
    face = ImageFont.truetype(BytesIO(font_bytes), 212)
    donor_face = ImageFont.truetype(str(FONT2), 212)
    image = Image.new('RGB', (1080, 340), '#f8f6f1')
    draw = ImageDraw.Draw(image)
    for i, label in enumerate(['463 页原刻', 'U+27BAD（取谷）', 'U+20646（取几）', '组合 U+E714']):
        draw.text((135+i*270, 28), label, font=label_font(19), fill='#222', anchor='mm')
    scan = Image.open(SCAN).convert('RGB')
    scan.thumbnail((242, 242))
    scan = scan.resize((242, round(scan.height*242/scan.width)))
    image.paste(scan, (14, 70+(242-scan.height)//2))
    draw.text((405, 185), '𧮭', font=donor_face, fill='#222', anchor='mm')
    draw.text((675, 185), '𠙆', font=donor_face, fill='#222', anchor='mm')
    draw.text((945, 185), '\ue714', font=face, fill='#222', anchor='mm')
    image.save(FIGURES/'result-comparison.png')
    small = Image.new('RGB', (1030, 400), '#f8f6f1')
    d = ImageDraw.Draw(small)
    d.text((25, 18), 'U+E714：16 / 24 / 32 / 48 px，横排与竖排', font=label_font(22), fill='#222')
    for i, size in enumerate([16, 24, 32, 48]):
        f = ImageFont.truetype(BytesIO(font_bytes), size)
        x = 25+i*235
        d.text((x, 67), f'{size}px', font=label_font(18), fill='#555')
        d.text((x, 108), '\ue714極', font=f, fill='#222')
        for j, c in enumerate('\ue714極劇'):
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
        glyph, parts = build(font0, font2)
        print(json.dumps({'digest': recipe['approved_glyph']['compiled_sha256'],
                          'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                          'metrics': recipe['metrics'], 'components': [
                              {k: p[k] for k in ('contours', 'source_bounds', 'bounds', 'transform')}
                              for p in parts]}, ensure_ascii=False))
        if args.preview:
            preview(font0, glyph, parts)
        if args.calibrate:
            calibrate(font0, font2, glyph)


if __name__ == '__main__':
    main()
