"""Second-pass zoom sheets: the candidates that were not ruled out on the 170 px review sheets (the nearer half of a
top-20 list, anything whose parts could not be said apart at that size, and every candidate later reported as a
same-form find), one sheet per target at 325 px with the print mask and the rough composition beside them.

    python3 zoom_sheets.py zoom-spec.json FIG-DIR [PACKAGES-DIR]

zoom-spec.json names the candidates per target and font (the list is the assistant's, written down after the first
pass); PACKAGES-DIR holds the first rough compositions (default: the simulation evidence's packages/). Output
zoom-<name>-<n>.png, seven candidates per sheet (print mask and rough composition in the first row).
"""
import json
import sys
from pathlib import Path

import fontTools.ttLib
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, EVID, FONTS, SIM, SOURCES
import sweep_sheets as S

SHORT = {'guji-plane0.ttf': 'P0', 'guji-plane2.ttf': 'P2', 'guji-planef.ttf': 'PF'}
ROW = 7


def main():
    spec = json.loads(Path(sys.argv[1]).read_text())
    out_dir = Path(sys.argv[2])
    packages = Path(sys.argv[3]) if len(sys.argv) > 3 else SIM / 'packages'
    out_dir.mkdir(parents=True, exist_ok=True)
    S.TILE, S.GLYPH, S.COLS = 340, 325, 3
    S.TITLE = ImageFont.truetype(S.HAN, 18)
    sweep = json.loads((EVID / 'shape-sweep-B.json').read_text())
    tops = {f['font']: f['top'] for f in sweep['fonts']}
    # candidates found under the print crop (checkpoint A) rather than under the rough composition are labelled with that rank
    sweep_a = json.loads((EVID / 'shape-sweep-A.json').read_text())
    tops_a = {f['font']: f['top'] for f in sweep_a['fonts']}
    for p in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf'):
        with fontTools.ttLib.TTFont(str(FONTS / p), lazy=True) as f:
            S._label_fonts.append((ImageFont.truetype(str(FONTS / p), 14), set(f.getBestCmap())))
    with fontTools.ttLib.TTFont(S.HAN, fontNumber=0, lazy=True) as f:
        S._label_fonts.insert(0, (ImageFont.truetype(S.HAN, 14), set(f.getBestCmap())))
    for t in TARGETS:
        name = t['name']
        if name not in spec:
            continue
        cells = [S.cell(Image.open(SOURCES / f'{name}-scan-mask.png'), f'原刻 @{t["page"]} {t["ids"]}', shade=True),
                 S.cell(Image.open(packages / t['key'] / 'rough.png'), '粗組合（第一版）', shade=True)]
        index = []
        for font_name, cps in spec[name].items():
            if font_name.startswith('_'):
                continue
            rank = {c['cp'][2:].upper(): (i + 1, c['score']) for i, c in enumerate(tops[font_name][name])}
            for cp_hex in cps:
                cp = int(cp_hex, 16)
                r, score = rank.get(cp_hex.upper()) or ((f'A#{i + 1}', c['score']) for i, c in enumerate(tops_a[font_name][name]) if c['cp'][2:].upper() == cp_hex.upper()).__next__()
                cells.append(S.cell(S.glyph_image(cp, FONTS / font_name, 760), f'{SHORT[font_name]} #{r} U+{cp:X} {score:.2f}', S.ids_of(cp)[:26]))
                index.append(dict(font=font_name, rank=r, cp=f'U+{cp:X}', score=score, ids=S.ids_of(cp)))
        for cp_hex, font_name, label in spec[name].get('_ref', []):
            cp = int(cp_hex, 16)
            cells.append(S.cell(S.glyph_image(cp, FONTS / font_name, 760), f'參照 {label} U+{cp:X}'))
        parts = []
        for i in range(0, len(cells), ROW):
            group = cells[i:i + ROW]
            while len(group) % S.COLS:
                group.append(S.cell(Image.new('L', (10, 10), 255), ''))
            n = len(parts) + 1
            size = S.sheet([(f'{t["code"]} {t["ids"]} @{t["page"]}　第 {n} 張：原刻遮罩｜粗組合｜候選（{"／".join(SHORT[f] for f in spec[name] if not f.startswith("_"))}）', group)],
                           out_dir / f'zoom-{name}-{n}.png', f'放大複核  @{t["page"]} {t["ids"]} {t["code"]} — 首行：原刻遮罩、粗組合；其餘為檢查點 B 裡未能排除的候選')
            parts.append(size)
        print(name, len(index), 'candidates', parts)


if __name__ == '__main__':
    main()
