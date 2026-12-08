"""Freeze the audited small-font recipes from repository outlines, print and station SVG."""
from hashlib import sha256
from pathlib import Path
import json
import sys
import tempfile

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.svgLib.path import parse_path
from fontTools.ttLib import TTFont
from scipy import ndimage

EVID = Path(__file__).resolve().parent
REPO = EVID.parents[3]
AUDIT = EVID.parent / '2026-12-08-all-draft-markers'
PREVIOUS = EVID.parent / '2026-12-04-descriptive-chars-font/scripts'
SOURCES = REPO / 'tools/fonts/sources'
FONTS = REPO / 'apps/guji-preview-grid/public/fonts'
FIG = EVID.parents[1] / 'figures' / EVID.name
sys.path[:0] = [str(PREVIOUS), str(REPO / 'tools/fonts')]
import build_glyphs as builder
import forms
from kangxi_font_patch import svg_path_d


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def image_source(id_, spec, stem):
    original = Image.open(AUDIT / 'scan' / f'{id_}.png').convert('L')
    original.save(SOURCES / f'{stem}-scan-original.png')
    left, top, right, bottom = spec.get('crop', (0, 0, 0, 0))
    gray = np.array(original)
    if left:
        gray[:, :left] = 255
    if top:
        gray[:top, :] = 255
    if right:
        gray[:, right:] = 255
    if bottom:
        gray[bottom:, :] = 255
    labels, _ = ndimage.label(gray < 128, structure=np.ones((3, 3)))
    counts = np.bincount(labels.ravel())
    mask = (labels > 0) & (counts[labels] >= spec.get('min_component_pixels', 5))
    mask_file = SOURCES / f'{stem}-scan-mask.png'
    Image.fromarray(np.where(mask, 0, 255).astype('uint8')).save(mask_file)
    return original, mask, mask_file


def centered_transform(bounds, face):
    x0, y0, x1, y1 = bounds
    # Use a square small-font face. One scale keeps the printed proportions.
    lo, bottom, hi, top = face
    scale = min((hi - lo) / (x1 - x0), (top - bottom) / (y1 - y0))
    return (scale, 0, 0, -scale, (lo + hi - scale * (x0 + x1)) / 2,
            (top + bottom + scale * (y0 + y1)) / 2)


def outline_ink(mask, face):
    binary = np.pad(mask.astype('uint8') * 255, 2)
    large = cv2.resize(binary, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    contours, _ = cv2.findContours(np.where(large >= 128, 255, 0).astype('uint8'),
                                   cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    rings = [cv2.approxPolyDP(contour, 1.25, True).reshape(-1, 2) for contour in contours
             if abs(cv2.contourArea(contour)) >= 19]
    assert rings and all(len(ring) >= 3 for ring in rings)
    points = np.concatenate(rings)
    bounds = (*points.min(axis=0), *points.max(axis=0))
    t = centered_transform(bounds, face)
    out = RecordingPen()
    pen = TransformPen(out, t)
    for ring in rings:
        # findContours assigns opposite winding to a hole. Flip the entire outline
        # once so outer contours match the small font in y-up coordinates.
        ring = ring[::-1]
        pen.moveTo(tuple(ring[0]))
        for xy in ring[1:]:
            pen.lineTo(tuple(xy))
        pen.closePath()
    return out, t


def outline_svg(path, face):
    data = svg_path_d(str(path))
    bounds = BoundsPen(None)
    parse_path(data, bounds)
    transform = centered_transform(bounds.bounds, face)
    out = RecordingPen()
    transform_pen = TransformPen(out, transform)
    # The station SVG uses negative outer / positive inner winding in y-down.
    parse_path(data, Cu2QuPen(transform_pen, 0.2, reverse_direction=True))
    return out, transform


def whole_glyph(spec, stem, mask, mask_path, font):
    method = spec['method']
    if method == 'svg':
        src = AUDIT / spec['svg']
        pen, transform = outline_svg(src, (42, -121, 982, 840))
    else:
        src = SOURCES / f'{stem}-scan-original.png'
        pen, transform = outline_ink(mask, (56, -117, 968, 831))
    pens = [pen]
    glyf = font['glyf']
    glyph = builder.to_glyph(pens, glyf)
    score = builder.tool_score(pens, int(spec['cp'], 16), 'guji-plane0.ttf', mask_path)
    glyph_box = [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax]
    recipe = dict(schema=2, scheme='compose', construction='outline-v1', revision=1,
                  font='guji-plane0.ttf', units_per_em=1024,
                  unicode_status='independent-codepoint-not-confirmed', donor_glyph_sha256={},
                  components=[dict(kind='source-outline', source=str(src.relative_to(REPO)),
                                   source_sha256=sha256(src.read_bytes()).hexdigest(),
                                   transform=[round(float(v), 8) for v in transform], source_type=method,
                                   path=builder.path_of(pens))],
                  approved_glyph=builder.freeze(glyph, glyf), metrics={'hmtx': [1024, glyph.xMin],
                  'vmtx': [1024, builder.VERTICAL_ORIGIN-glyph.yMax]},
                  verification={'max_chamfer': float(np.ceil((score + .25) * 2) / 2),
                                'chamfer_to_print_gate': round(score, 3)},
                  checks={'box':glyph_box,'contours':glyph.numberOfContours,'points':len(glyph.coordinates)})
    return recipe, pens


def component_pairs(parts, roles, known):
    for part, role in zip(parts, roles):
        if (part, role) not in known:
            found = forms.form(part, role)
            known[part, role] = {key:found[key] for key in ('ids','role','ok','n_analogs','tried')} | {
                'groups': [[forms.record(item) for item in group] for group in found['groups']]
            }


def main():
    plan = {id_: spec for id_, spec in json.loads((EVID/'plan.json').read_text()).items() if 'method' in spec}
    records = {r['id']: r for r in json.loads((AUDIT/'inventory.json').read_text())['rows'] if 'id' in r}
    pairs = {}
    with TTFont(FONTS/'guji-plane0.ttf') as plane0, tempfile.TemporaryDirectory() as temp:
        built = []
        for id_, spec in plan.items():
            row = records[id_]
            code, shape = spec['cp'], spec['shape']
            pua = code.startswith('E')
            stem = code.lower() if pua else 'u'+code.lower()
            print(id_, code, spec['method'], flush=True)
            source, mask, mask_file = image_source(id_, spec, stem)
            if spec['method'] == 'components':
                stacked = shape.startswith('⿱')
                structure = 'tb' if stacked else 'lr'
                roles = ('above','below') if stacked else ('left','right')
                parts = spec['parts']
                component_pairs(parts, roles, pairs)
                params = dict(structure=structure, parts=parts)
                target = dict(code='U+'+code, name=stem, cat='D' if pua else 'C', page=row['page'],
                              headword=row['headword'], site_para=row['context'], ids=shape, token=row['marker'])
                recipe, pens = builder.package(builder.Builder(pairs), target, params, Path(temp)/stem)
                recipe['generator_inputs'] = dict(parts=parts, structure=structure,
                                                  forms=str((EVID/'component-forms.json').relative_to(REPO)))
            else:
                recipe, pens = whole_glyph(spec, stem, mask, mask_file, plane0)
            recipe.update(page=row['page'], description=f"武英殿本 @{row['page']}「{row['headword']}」條的 {shape}。",
                          descriptive_ids=shape, generator=str(Path(__file__).resolve().relative_to(REPO)),
                          scan_source=f'tools/fonts/sources/{stem}-scan-original.png')
            if 'shape_note' in spec:
                recipe['shape_note'] = spec['shape_note']
                recipe['related_characters'] = spec['related_characters']
            dump(SOURCES/f'{stem}-songti-v1.json', recipe)
            built.append((row, code, source, pens, recipe['verification']))
        dump(EVID/'component-forms.json', list(pairs.values()))
        review(built)


def review(built):
    tile_width, tile_height = 144, 132
    sheet = Image.new('L',(5*tile_width,len(built)*tile_height),244)
    draw = ImageDraw.Draw(sheet)
    label = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',16)
    for i, (row, code, source, pens, verify) in enumerate(built):
        print(code,verify,flush=True)
        images = [source.resize((108,108)),*(builder.image_of(pens, size) for size in (112,72,40,24))]
        titles = [f"{row['page']} original",f'U+{code}','72 px','40 px','24 px']
        for j,(image,title) in enumerate(zip(images,titles)):
            tile = ImageOps.contain(image,(122,102))
            x,y = j*tile_width,i*tile_height
            sheet.paste(tile,(x+(tile_width-tile.width)//2,y+3+(102-tile.height)//2))
            draw.text((x+10,y+109),title,font=label,fill=0)
    sheet.save(FIG/'glyph-review.png')


if __name__ == '__main__':
    main()
