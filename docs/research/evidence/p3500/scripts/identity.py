# -*- coding: utf-8 -*-
"""The identity of the printed form, as pictures and as numbers (figures/p3500/identity-*.png, <event>/identity.json):
the printed cell beside the code point as the production small font (guji-plane2), HanaMinB and the vendor's plane-2
font draw it, beside the near kin (珵, the character whose vulgar form the target is said to be), the two parts on
their own and the headword; the cell's left and right halves at ×10 beside the same halves of the production glyph; and
the chamfer distance of the print crop to each candidate under the sweep tool's ruler (the patcher's norm_ink and
chamfer, imported) — a number for the record, not a proof: the conclusion is read off the pictures.

What the pictures show (read by the assistant, 2026-12-08): the print has the jade form of 王 on the left (three horizontals and a
vertical, the bottom stroke rising at its right end) and 任 on the right — a left-falling stroke that turns into the short horizontal
above (the top left of 任), and 壬: a short falling stroke on top, two horizontals, the long vertical, the bottom horizontal. There is no enclosure
anywhere: the near kin 珵, the character whose vulgar form the entry calls the target, has 口 at the top right instead of that stroke, so the print
is not 珵. The glyph of U+2DE46 in guji-plane2, the vendor's plane-2 glyph (the same bytes) and HanaMinB's have the same parts in the
same places. The numbers do not say it by themselves: the large glyph of the near kin 珵 is nearer to the print (2.002) than the code
point's own small glyph (3.291), because a large glyph has the print's weight.

    var/venvs/scan-grid/bin/python identity.py"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CH, CHENG, EVID, FIG, FONTS, HEAD, LEFT, REPO, RIGHT, T  # noqa: E402

sys.path.insert(0, str(REPO / 'tools/fonts'))
import guji_font_sweep as SW  # noqa: E402  (the same-form search tool: its renderer and its ink rule)
from guji_pua_patch import chamfer, norm_ink  # noqa: E402  (the ruler of the write gate)

REF = {'HanaMinB': Path.home() / 'Library/Fonts/HanaMinB.ttf', 'vendor-plane2': Path.home() / 'Library/Fonts/中华书局宋体02平面_20221110.TTF'}
LABEL = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 15)
assert ord(CH) == 0x2DE46 and ord(CHENG) == 0x73F5 and ord(HEAD) == 0x73FD and ord(LEFT) == 0x738B and ord(RIGHT) == 0x4EFB


def code(cp):
    return f'U+{cp:04X}' if cp <= 0xFFFF else f'U+{cp:05X}'


def glyph(font, cp, px):
    """the character drawn from the font at px px, or None when the font does not map it"""
    from fontTools.ttLib import TTFont
    with TTFont(str(font), lazy=True) as f:
        if cp not in f.getBestCmap():
            return None
    face = ImageFont.truetype(str(font), px)
    im = Image.new('L', (px + 60, px + 60), 255)
    ImageDraw.Draw(im).text((px / 2 + 30, px / 2 + 30 + px * 0.05), chr(cp), font=face, fill=0, anchor='mm')
    return im if im.getbbox() else None


def row(cells, out, cell_w=None):
    """cells: (picture or None, label); pictures are pasted on a light ground, labelled underneath"""
    w = cell_w or max((p.width if p else 0) for p, _ in cells) + 20
    h = max((p.height if p else 0) for p, _ in cells)
    im = Image.new('L', (w * len(cells) + 10, h + 60), 235)
    d = ImageDraw.Draw(im)
    for i, (p, label) in enumerate(cells):
        x = 10 + i * w
        if p is not None:
            im.paste(p, (x + (w - 20 - p.width) // 2, 10))
        d.text((x, h + 24), label, font=LABEL, fill=0)
    im.save(FIG / out)
    print(out, im.size)


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    P0, P2, PL = (FONTS / n for n in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-large.ttf'))
    fonts = {'guji-plane0': P0, 'guji-plane2': P2, 'guji-large': PL, **REF}
    for p in fonts.values():
        assert p.is_file(), p
    # the print crop is the query, under the tool's own ink rule
    query_image = SW.flatten(Image.open(EVID / 'queries' / 'occ1-scan-original.png'))
    qmask, qbox = SW.ink_mask(query_image)
    query = norm_ink(qmask)
    candidates = [  # (font, character, what it is)
        ('guji-plane2', CH, 'the code point, as the production small font draws it (what the app will show)'),
        ('HanaMinB', CH, 'the code point in the reference font'),
        ('vendor-plane2', CH, 'the code point in the vendor\'s plane-2 font (the upstream of guji-plane2)'),
        ('guji-plane0', CHENG, 'near kin: the character whose vulgar form the target is said to be (呈 for 任)'),
        ('guji-large', CHENG, 'near kin, large'),
        ('guji-plane0', RIGHT, 'the right part on its own'),
        ('guji-plane0', LEFT, 'the left part on its own'),
        ('guji-large', HEAD, 'the headword of the entry'),
    ]
    facts, distances = {}, {}
    for key, ch, what in candidates:
        cp = ord(ch)
        face = ImageFont.truetype(str(fonts[key]), SW.FONT_PX)
        im = SW.render(cp, face)
        ink = np.asarray(im) < 128
        norm = norm_ink(ink)
        distances[f'{key} {code(cp)}'] = dict(char=ch, code=code(cp), what=what, font=fonts[key].name, chamfer_to_the_print=round(float(chamfer(norm, query)), 4))
    small = 300
    pic = query_image.crop(query_image.getbbox())
    pic = pic.resize((pic.width * 4, pic.height * 4), Image.LANCZOS)
    cells = [(pic, 'print (scan crop) ×4')] + [(glyph(fonts[k], ord(c), small), f'{k} {code(ord(c))}') for k, c, _ in candidates[:3]]
    cells += [(glyph(P0, ord(CHENG), small), f'guji-plane0 {code(ord(CHENG))} (near kin)'), (glyph(P0, ord(RIGHT), small), f'guji-plane0 {code(ord(RIGHT))}'),
              (glyph(P0, ord(LEFT), small), f'guji-plane0 {code(ord(LEFT))}')]
    row(cells, 'identity-sheet.png')
    px = 440
    big = query_image.crop(query_image.getbbox())
    big = big.resize((big.width * 6, big.height * 6), Image.LANCZOS)
    row([(big, 'print ×6')] + [(glyph(fonts[k], ord(CH), px), f'{k} {code(ord(CH))}') for k in ('guji-plane2', 'HanaMinB', 'vendor-plane2')]
        + [(glyph(P0, ord(CHENG), px), f'guji-plane0 {code(ord(CHENG))} (near kin)')], 'identity-zoom.png')
    # the halves of the print and of the production glyph: left half and right half at about the same height
    prod = glyph(P2, ord(CH), 460)
    pa = np.asarray(prod) < 128
    ys, xs = np.nonzero(pa)
    prod = prod.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    q = query_image.crop(query_image.getbbox())
    scale = prod.height / q.height
    qs = q.resize((round(q.width * scale), round(q.height * scale)), Image.LANCZOS)
    sheet = Image.new('L', (qs.width + prod.width + 60, max(qs.height, prod.height) + 40), 235)
    sheet.paste(qs, (10, 10))
    sheet.paste(prod, (qs.width + 40, 10))
    ImageDraw.Draw(sheet).text((10, max(qs.height, prod.height) + 14), f'print ×{scale:.1f} | guji-plane2 {code(ord(CH))}', font=LABEL, fill=0)
    sheet.save(FIG / 'halves-print-and-plane2.png')
    print('halves-print-and-plane2.png', sheet.size, 'scale', round(scale, 2))
    # the glyphs of the three fonts compared as data: contours, points, box, advance; and whether production and vendor are the same bytes
    import hashlib
    from fontTools.ttLib import TTFont
    g = {}
    for key in ('guji-plane2', 'HanaMinB', 'vendor-plane2'):
        with TTFont(str(fonts[key]), lazy=True) as f:
            name = f.getBestCmap()[ord(CH)]
            glyf = f['glyf']
            gl = glyf[name]
            coords, ends, flags = gl.getCoordinates(glyf)
            g[key] = dict(glyph=name, contours=gl.numberOfContours, points=len(coords), box=[gl.xMin, gl.yMin, gl.xMax, gl.yMax], advance=f['hmtx'][name][0],
                          has_instructions=bool(gl.program.bytecode) if hasattr(gl, 'program') else False, compiled_sha256=hashlib.sha256(gl.compile(glyf)).hexdigest(),
                          units_per_em=f['head'].unitsPerEm)
    out = dict(event=EVID.name, target=T['code'], ids=T['ids'], print_crop=dict(path='queries/occ1-scan-original.png', ink_box=qbox), ruler='guji_pua_patch.norm_ink (128 grid, long side 120, centred) + chamfer, as guji_font_sweep.py scores candidates',
               note='a distance tells same form and near form apart only together with the pictures (2026-12-07: a same form scored 1.97, a near form 1.59)',
               distances=distances, glyphs=g)
    (EVID / 'identity.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    for k, v in distances.items():
        print(f"  {v['chamfer_to_the_print']:6.3f}  {k:34s} {v['what']}")
    for k, v in g.items():
        print('  glyph', k, v)


if __name__ == '__main__':
    main()
