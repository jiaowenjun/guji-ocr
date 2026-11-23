#!/usr/bin/env python3
"""Rebuild U+E715 ⿰亻𡿺 from complete small-font components.

Default checks the frozen recipe without writing a font. --write-recipe writes
the authoring JSON; production insertion uses guji_pua_patch.py. --preview renders
production bytes after insertion or an in-memory diagnostic font before it.
--calibrate records scan-distance controls. Neither option writes a font.

Second station-transcription divergence (after E712): the station paragraph
writes 〈亻𡿸〉 (U+21FF8, IDS ⿳巛一囚) while the woodblock shows ⿱巛囟, which
is 𡿺 U+21FFA — CHISE lists 惱 as ⿰忄𡿺, so 惱's right half IS the required
component. calibrate() therefore scores the station form itself as a control.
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
RECIPE = ROOT / 'tools/dataset/font-sources/e715-songti-v1.json'
SCAN = ROOT / 'tools/dataset/font-sources/e715-scan-original.png'
FIGURES = ROOT / 'docs/research/figures/e715'
# Both donors live in the target font itself.
DONOR_INTERNAL = {
    '344E': 'bc01105fea9264f980754e330262ba97bfbd6b3e6cbcb3122f2b36b1493962f9',  # 㑎
    '60F1': 'a9c2e9000f89981f7a3fa95058c07fafba4019fe8b6a7c9606162ad87acc6a5b',  # 惱
}
# 㑎's 亻 tops out at 858; a global -10 shift lands yMax on 848 so the insert
# inherits the anchor vertical origin. RIGHT_TARGET is the PRE-shift box: the
# right half keeps the ~7-unit inset it has beside 忄 in 惱, and starts 17 units
# past the 亻 arm tip.
GLOBAL_SHIFT_Y = -10.0
RIGHT_TARGET = (376.0, -117.0, 1008.0, 851.0)


def verify_donors(font0):
    if font0['head'].unitsPerEm != 1024:
        raise ValueError('Expected 1024-unit Songti fonts')
    cmap = font0.getBestCmap()
    for cp, expected in DONOR_INTERNAL.items():
        name = cmap[int(cp, 16)]
        if hashlib.sha256(font0['glyf'][name].compile(font0['glyf'])).hexdigest() != expected:
            raise ValueError(f'Donor U+{cp} changed; review the source contours')


def _right_transform(source):
    box = in_box(source, RIGHT_TARGET)
    return Transform(box.xx, box.xy, box.yx, box.yy, box.dx, box.dy + GLOBAL_SHIFT_Y)


def build(font0):
    verify_donors(font0)
    parts, pen = [], TTGlyphPen(font0.getGlyphSet())
    plan = [
        ('㑎', [1], None, '左亻（㑎的完整单人旁，撇竖连体单轮廓）', '#2563a6'),
        ('惱', [0, 1, 3, 4, 5, 6], RIGHT_TARGET, '右𡿺（惱的完整右部六轮廓：巛三笔＋囟）', '#258054'),
    ]
    for char, indices, target, role, color in plan:
        source = RecordingPen()
        outlines = contours(font0, char)
        if len(outlines) != (5 if char == '㑎' else 9):
            raise ValueError('Donor contour inventory changed')
        for i in indices:
            outlines[i].replay(source)
        transform = Transform(1, 0, 0, 1, 0, GLOBAL_SHIFT_Y) if target is None else _right_transform(source)
        if transform.xx * transform.yy - transform.xy * transform.yx <= 0:
            raise ValueError('Reflected source component')
        result = moved(source, transform)
        result.replay(pen)
        src, dst = SVGPathPen(None), SVGPathPen(None)
        source.replay(src)
        result.replay(dst)
        parts.append({
            'source_char': char, 'codepoint': f'U+{ord(char):X}',
            'source_font': 'guji-plane0.ttf', 'contours': indices, 'role': role,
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


def make_recipe(font0):
    glyph, parts = build(font0)
    return {
        'schema': 2, 'scheme': 'compose',
        'construction': 'left-radical-of-u344e-and-right-component-of-u60f1',
        'description': 'U+E715：康熙 @452 㑎条「【姓苑】作〈亻𡿺〉」；仅小字，完整构形不得用㑎、惱或𡿸（站方误写）代替。',
        'units_per_em': 1024, 'font': 'guji-plane0.ttf',
        'generator': 'tools/dataset/guji_ren_nao_components.py',
        'scan_source': 'tools/dataset/font-sources/e715-scan-original.png',
        'descriptive_ids': '⿰亻𡿺',
        'unicode_status': 'independent-codepoint-not-confirmed',
        'unicode_note': 'CHISE 无 ⿰亻𡿺 已编码字；惱 U+60F1 = ⿰忄𡿺。站方段落写作〈亻𡿸〉（U+21FF8，IDS ⿳巛一囚），用户依原图判定为误写，木刻实为 ⿱巛囟 即 𡿺 U+21FFA。',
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
        'metrics': {'hmtx': [1024, glyph.xMin], 'vmtx': [1024, 870 - glyph.yMax]},
        'verification': {
            'max_chamfer': 4.25,
            'min_component_gap_units': 16,
            'note': 'The composition (4.088) is the best of every control: headword 㑎 4.659, wrong-left 惱 4.394, station form ⿰亻𡿸 5.637, bare 𡿺 5.453, bare 𡿸 5.384, right-only 5.866, left-only 12.550. The station form shares the identical 亻, so its 1.55 deficit is attributable to the bottom-right component alone (囟 versus 一囚) and corroborates the user correction. Gate 4.25 sits between the composition and the nearest confusable. Identity still rests on the user transcription, stroke-level review and CHISE 惱=⿰忄𡿺; the score is corroboration. Exact donor provenance, frozen outline hash, non-overlap and small-size rendering are mandatory independent checks.',
        },
        'note': 'Two complete native plane0 components, seven contours. 亻 from 㑎 c1, 𡿺 (巛＋囟) from 惱 c0/1/3/4/5/6; the whole composition is shifted -10 y so yMax lands on 848. No standard codepoint or donor font is altered.',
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
    """pieces: iterable of (recording, transform)."""
    pen = TTGlyphPen(font0.getGlyphSet())
    for rec, transform in pieces:
        moved(rec, transform).replay(pen)
    glyph = pen.glyph()
    glyph.recalcBounds(font0['glyf'])
    return glyph


def _record(font, char, indices):
    rec = RecordingPen()
    for i in indices:
        contours(font, char)[i].replay(rec)
    return rec


def calibrate(font0, glyph, font2):
    """Record the scan metric's limits without changing production fonts."""
    from guji_pua_patch import norm_ink, chamfer
    left_rec = _record(font0, '㑎', [1])
    left_tf = Transform(1, 0, 0, 1, 0, GLOBAL_SHIFT_Y)
    right_rec = _record(font0, '惱', [0, 1, 3, 4, 5, 6])
    # The exact form the station wrote: the same 亻 beside 𡿸 U+21FF8.
    station_rec = _record(font2, '𡿸', list(range(len(contours(font2, '𡿸')))))
    _hijack(font0, 0xE702, glyph)
    _hijack(font0, 0x4EBA, _glyph(font0, [(left_rec, left_tf)]))
    _hijack(font0, 0x4E00, _glyph(font0, [(right_rec, _right_transform(right_rec))]))
    _hijack(font0, 0x5FC4, _glyph(font0, [(left_rec, left_tf), (station_rec, _right_transform(station_rec))]))
    blob = BytesIO()
    font0.save(blob)
    face = ImageFont.truetype(BytesIO(blob.getvalue()), 220)
    donor_face = ImageFont.truetype(str(FONT2), 220)
    mask_path = ROOT/'tools/dataset/font-sources/e715-scan-mask.png'
    mask = norm_ink(np.asarray(Image.open(mask_path).convert('L')) < 128)
    scores, order = {}, []
    for label, cp, f in [('composition', 0xE702, face), ('left-only', 0x4EBA, face),
                         ('right-only', 0x4E00, face), ('station-form-亻𡿸', 0x5FC4, face),
                         ('headword-㑎', 0x344E, face), ('wrong-left-惱', 0x60F1, face),
                         ('𡿺-alone-plane2', 0x21FFA, donor_face),
                         ('𡿸-alone-plane2', 0x21FF8, donor_face)]:
        image = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(image).text((44, 44), chr(cp), font=f, fill=0)
        scores[label] = float(chamfer(norm_ink(np.asarray(image) < 128), mask))
        order.append(label)
    output = ROOT/'docs/research/evidence/e715/chamfer-calibration.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'method': 'norm_ink128 and PIL220 at (44,44), matching patcher; temporary diagnostic slots in memory only',
        'input': str(mask_path.relative_to(ROOT)),
        'input_sha256': hashlib.sha256(mask_path.read_bytes()).hexdigest(),
        'provisional_gate': 4.0, 'scores': scores,
        'glyph_sha256': hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest(),
        'decision': 'The decisive control is station-form-亻𡿸: it shares the identical 亻 with the composition, so any score gap is attributable to the bottom-right component alone (囟 versus 一囚). Identity still rests on the user transcription and stroke-level review; the score is corroboration.',
    }, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps(scores, ensure_ascii=False))


def preview(font0, glyph, parts):
    FIGURES.mkdir(parents=True, exist_ok=True)
    name = font0.getBestCmap().get(0xE715)
    if name is not None:
        if font0['glyf'][name].compile(font0['glyf']) != glyph.compile(font0['glyf']):
            raise ValueError('Production E715 differs from rebuilt composition')
        font_bytes = FONT0.read_bytes()
    else:
        _hijack(font0, 0xE715, glyph)
        blob = BytesIO()
        font0.save(blob)
        font_bytes = blob.getvalue()
    face = ImageFont.truetype(BytesIO(font_bytes), 212)
    image = Image.new('RGB', (1080, 340), '#f8f6f1')
    draw = ImageDraw.Draw(image)
    for i, label in enumerate(['452 页原刻', 'U+344E（取左半）', 'U+60F1（取右半）', '组合 U+E715']):
        draw.text((135+i*270, 28), label, font=label_font(19), fill='#222', anchor='mm')
    scan = Image.open(SCAN).convert('RGB')
    scan.thumbnail((242, 242))
    scan = scan.resize((242, round(scan.height*242/scan.width)))
    image.paste(scan, (14, 70+(242-scan.height)//2))
    draw.text((405, 185), '㑎', font=face, fill='#222', anchor='mm')
    draw.text((675, 185), '惱', font=face, fill='#222', anchor='mm')
    draw.text((945, 185), '\ue715', font=face, fill='#222', anchor='mm')
    image.save(FIGURES/'result-comparison.png')
    small = Image.new('RGB', (1030, 400), '#f8f6f1')
    d = ImageDraw.Draw(small)
    d.text((25, 18), 'U+E715：16 / 24 / 32 / 48 px，横排与竖排', font=label_font(22), fill='#222')
    for i, size in enumerate([16, 24, 32, 48]):
        f = ImageFont.truetype(BytesIO(font_bytes), size)
        x = 25+i*235
        d.text((x, 67), f'{size}px', font=label_font(18), fill='#555')
        d.text((x, 108), '作\ue715。', font=f, fill='#222')
        for j, c in enumerate('作\ue715。'):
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
        recipe = make_recipe(font0)
        if args.write_recipe:
            RECIPE.write_text(json.dumps(recipe, ensure_ascii=False, indent=2)+'\n')
        elif json.loads(RECIPE.read_text()) != recipe:
            raise SystemExit('Rebuilt recipe differs from frozen data')
        glyph, parts = build(font0)
        print(json.dumps({'digest': recipe['approved_glyph']['compiled_sha256'],
                          'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                          'metrics': recipe['metrics'], 'components': [
                              {k: p[k] for k in ('contours', 'source_bounds', 'bounds', 'transform')}
                              for p in parts]}, ensure_ascii=False))
        if args.preview:
            preview(font0, glyph, parts)
        if args.calibrate:
            calibrate(font0, glyph, font2)


if __name__ == '__main__':
    main()
