"""Freeze the small Songti form ⿱周口 for the @910 字彙補 quotation."""
import hashlib
import json
from pathlib import Path
import sys

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont, ImageOps

EVIDENCE = Path(__file__).resolve().parent
ROOT = EVIDENCE.parents[3]
FIGURES = EVIDENCE.parents[1] / 'figures/p0910'
FONTS = ROOT / 'apps/guji-preview-grid/public/fonts'
SOURCES = ROOT / 'tools/fonts/sources'
sys.path.insert(0, str(EVIDENCE.parent / '2026-12-04-descriptive-chars-font/scripts'))
import build_glyphs as glyphs

FONT = 'guji-plane0.ttf'
CP = 0xE754
MASK = SOURCES / 'e754-scan-mask.png'
PARTS = (('周', 'above', (83, 158, 946, 842)), ('口', 'below', (330, -108, 884, 139)))


def build():
    original = Image.open(EVIDENCE / 'scan.png').convert('L')
    original.point(lambda val: 0 if val < 138 else 255).save(MASK)
    with TTFont(FONTS / FONT) as font:
        parts, sources, hashes = [], [], {}
        for char, role, (left, bottom, right, top) in PARTS:
            pens = glyphs.contours(font, char)
            source_box = glyphs.ubox(pens)
            # Retain strokes as space is reduced. Keep the lower 口 narrower and
            # slightly right of the upper part's centre, as in the printed form.
            pens, x_fit = glyphs.condense(pens, 0, right - left)
            pens, y_fit = glyphs.condense(pens, 1, top - bottom)
            old_left, old_bottom, _, _ = glyphs.ubox(pens)
            offset = (left - old_left, bottom - old_bottom)
            pens = glyphs.map_points(pens, lambda x: x + offset[0], lambda y: y + offset[1])
            name = font.getBestCmap()[ord(char)]
            code = f'{ord(char):04X}'
            hashes[code] = hashlib.sha256(font['glyf'][name].compile(font['glyf'])).hexdigest()
            sources.append(dict(kind='native', role=role, source_char=char, codepoint='U+'+code,
                                font=FONT, source_box=source_box, source_contours=list(range(len(pens))),
                                x_fit=x_fit, y_fit=y_fit, translation=offset, box=glyphs.ubox(pens),
                                path=glyphs.path_of(pens)))
            parts.extend(pens)
        new = glyphs.to_glyph(parts, font['glyf'])
        frozen = glyphs.freeze(new, font['glyf'])
        assert new.numberOfContours == 6
        assert glyphs.ubox(parts)[1] == PARTS[1][2][1]
        measure = glyphs.tool_score(parts, CP, FONT, MASK)
        gate = 0.5 * (int((measure + .25) * 2) + 1)
        recipe = dict(schema=2, scheme='compose', construction='outline-v1', revision=1,
                      font=FONT, units_per_em=1024, unicode_status='independent-codepoint-not-confirmed',
                      page=910, descriptive_ids='⿱周口',
                      description='武英殿本 @910 𠵁條「【字彙補】書作」後的刊本異體。',
                      scan_source=str((EVIDENCE / 'scan.png').relative_to(ROOT)),
                      generator=str(Path(__file__).resolve().relative_to(ROOT)),
                      scan_sha256=hashlib.sha256((EVIDENCE / 'scan.png').read_bytes()).hexdigest(),
                      mask=dict(path=str(MASK.relative_to(ROOT)), threshold=138),
                      components=sources, donor_glyph_sha256=hashes, approved_glyph=frozen,
                      metrics=dict(hmtx=[1024,new.xMin],vmtx=[1024,glyphs.VERTICAL_ORIGIN-new.yMax]),
                      verification=dict(max_chamfer=gate, print_chamfer=round(measure,3)),
                      checks=dict(bbox=[new.xMin,new.yMin,new.xMax,new.yMax],contours=new.numberOfContours,
                                  points=len(new.coordinates)))
        (SOURCES / 'e754-songti-v1.json').write_text(json.dumps(recipe, ensure_ascii=False, indent=2) + '\n')
        print(recipe['verification'], recipe['checks'])
    render_review(original, parts)


def render_review(original, parts):
    out = Image.new('L',(635,160),245)
    draw = ImageDraw.Draw(out)
    label = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',15)
    for i, (image, caption) in enumerate(zip(
        [original.resize((103, 95)), *(glyphs.image_of(parts, s) for s in (120,72,40,24))],
        ['@910 printed','U+E754','72 px','40 px','24 px'],
    )):
        tile = ImageOps.contain(image,(121,121))
        out.paste(tile,(i*127+(127-tile.width)//2,7+(121-tile.height)//2))
        draw.text((i*127+10,135),caption,font=label,fill=0)
    out.save(FIGURES / 'glyph-review.png')


if __name__ == '__main__':
    build()
