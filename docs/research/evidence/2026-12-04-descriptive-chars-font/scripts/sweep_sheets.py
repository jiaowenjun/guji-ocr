"""Compact review sheets for the two checkpoints, from the sweep tool's JSON (the tool's own --sheet layout makes one
page per four candidates; for 34 targets that would be some 700 files, so the same candidates are laid out denser here):

    python3 sweep_sheets.py A|B OUT-DIR REVIEW-TEMPLATE.json

A: one sheet per target — a row per query (the print crop, then each donor the description names), the query tile
   first (shaded), followed by the font's top 5.
B: one sheet per target — a block per small font: the first rough composition (shaded), then the top 20, in rows of seven.
Tiles are 170 px (assistant-decided; the candidates are rendered at 440 px and reduced). Every candidate is labelled
with its rank, code point, distance and — for encoded code points — its IDS from the local CHISE snapshot, so the parts
can be said out loud one by one (docs/font-replenishment-spec.md §3.1). The template lists every candidate with a
blank `parts` field; the review fills it in (sweep-review.json).
"""
import json
import sys
from pathlib import Path

import numpy as np
import fontTools.ttLib
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, EVID, SCRATCH, FONTS, SURVEY

TILE, GLYPH, COLS = 170, 150, 7
HAN = '/System/Library/Fonts/Hiragino Sans GB.ttc'
TITLE = ImageFont.truetype(HAN, 17)

sys.path.insert(0, str(SURVEY / 'scripts'))
import idslib as L  # CHISE / cjkvi / Unihan snapshot of the survey


def ids_of(cp):
    if cp >= 0xF0000:
        return '廠商私用碼'
    ts = L.IDS.get(cp)
    return L.show(ts[0]) if ts else '（索引無 IDS）'


_label_fonts = []


def label_font(ch):
    for path in _label_fonts:
        if ord(ch) in path[1]:
            return path
    return None


def draw_text(draw, xy, s, fill=0):
    x, y = xy
    for ch in s:
        f, cmap = label_font(ch) or _label_fonts[0]
        if ord(ch) not in cmap:
            f = _label_fonts[-1][0]
        draw.text((x, y), ch, font=f, fill=fill)
        x += f.getlength(ch)


def fit(image):
    """crop to the ink and reduce so the long side is GLYPH px"""
    ys, xs = np.nonzero(np.asarray(image.convert('L')) < 128)
    if len(xs):
        pad = 14
        image = image.crop((max(0, int(xs.min()) - pad), max(0, int(ys.min()) - pad), min(image.width, int(xs.max()) + pad + 1), min(image.height, int(ys.max()) + pad + 1)))
    scale = GLYPH / max(image.size)
    return image.convert('L').resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)


def cell(image, line1, line2='', shade=False):
    c = Image.new('L', (TILE, TILE), 236 if shade else 255)
    im = fit(image)
    c.paste(im, ((TILE - im.width) // 2, 18 + (GLYPH - im.height) // 2))
    d = ImageDraw.Draw(c)
    draw_text(d, (3, 2), line1, 60 if shade else 0)
    if line2:
        draw_text(d, (3, TILE - 16), line2, 70)
    return c


def glyph_image(cp, font_path, px=440):
    face = ImageFont.truetype(str(font_path), px)
    image = Image.new('L', (px * 2 + 40, px * 2 + 40), 255)
    ImageDraw.Draw(image).text((px // 2, px // 2), chr(cp), font=face, fill=0)
    return image


def sheet(groups, out, title):
    """groups: list of (heading, cells [PIL 'L' TILE×TILE]); each group starts on a new row of COLS cells."""
    heights = sum(-(-len(cells) // COLS) * TILE + 22 for _, cells in groups)
    W = COLS * TILE + 8
    out_img = Image.new('L', (W, heights + 44), 255)
    draw = ImageDraw.Draw(out_img)
    draw_text(draw, (6, 6), title)
    y = 40
    for heading, cells in groups:
        draw_text(draw, (6, y + 2), heading, 90)
        y += 22
        for i, c in enumerate(cells):
            out_img.paste(c, (4 + (i % COLS) * TILE, y + (i // COLS) * TILE))
        y += -(-len(cells) // COLS) * TILE
    out_img.save(out, optimize=True)
    return out_img.size


def main():
    which, out_dir, template_path = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    out_dir.mkdir(parents=True, exist_ok=True)
    sweep = json.loads((EVID / f'shape-sweep-{which}.json').read_text())
    plan = json.loads((EVID / f'sweep-plan-{which}.json').read_text())
    for p in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf'):
        with fontTools.ttLib.TTFont(str(FONTS / p), lazy=True) as f:
            _label_fonts.append((ImageFont.truetype(str(FONTS / p), 13), set(f.getBestCmap())))
    with fontTools.ttLib.TTFont(HAN, fontNumber=0, lazy=True) as f:      # the system font carries the common characters of the labels
        _label_fonts.insert(0, (ImageFont.truetype(HAN, 13), set(f.getBestCmap())))
    tops = {f['font']: f['top'] for f in sweep['fonts']}
    template = []
    for t in TARGETS:
        name = t['name']
        if which == 'A':
            groups = []
            font_name = 'guji-planef.ttf'
            for q in [name] + [f'donor-U+{ord(ch):04X}' for ch in t['donors']]:
                cands = [(int(c['cp'][2:], 16), c['score']) for c in tops[font_name][q]]
                if q == name:
                    qimg, qlabel = Image.open(SCRATCH / plan['queries'][name]['file']), f'原刻 {name} {t["ids"]}'
                else:
                    qimg, qlabel = glyph_image(int(q[8:], 16), FONTS / plan['donors'][q]['rendered_from']), f'供體 {plan["donors"][q]["char"]} {q[6:]}'
                cells = [cell(qimg, qlabel, shade=True)]
                for i, (cp, score) in enumerate(cands):
                    cells.append(cell(glyph_image(cp, FONTS / font_name), f'{i+1} U+{cp:X} {score:.2f}', ids_of(cp)[:15]))
                    template.append(dict(checkpoint='A', target=name, font=font_name, query=q, rank=i + 1, cp=f'U+{cp:X}', score=score, ids=ids_of(cp), parts='', same_form=None))
                groups.append((f'查詢：{qlabel}', cells))
            size = sheet(groups, out_dir / f'sweep-A-{name}.png', f'檢查點 A  @{t["page"]} {t["ids"]} {t["code"]} — 只掃 guji-planef，每個查詢前 5 名')
        else:
            groups = []
            for font_name in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf'):
                cands = [(int(c['cp'][2:], 16), c['score']) for c in tops[font_name][name]]
                cells = [cell(Image.open(SCRATCH / plan['queries'][name]['file']), f'粗組合 {name} {t["ids"]}', shade=True)]
                for i, (cp, score) in enumerate(cands):
                    cells.append(cell(glyph_image(cp, FONTS / font_name), f'{i+1} U+{cp:X} {score:.2f}', ids_of(cp)[:15]))
                    template.append(dict(checkpoint='B', target=name, font=font_name, rank=i + 1, cp=f'U+{cp:X}', score=score, ids=ids_of(cp), parts='', same_form=None))
                groups.append((f'{font_name}：粗組合為查詢，前 {len(cands)} 名', cells))
            size = sheet(groups, out_dir / f'sweep-B-{name}.png', f'檢查點 B  @{t["page"]} {t["ids"]} {t["code"]} — 粗組合為查詢，三份小字字體各前 20 名')
        print(name, size)
    template_path.write_text(json.dumps(template, ensure_ascii=False, indent=1) + '\n')
    print(len(template), 'candidates listed')


if __name__ == '__main__':
    main()
