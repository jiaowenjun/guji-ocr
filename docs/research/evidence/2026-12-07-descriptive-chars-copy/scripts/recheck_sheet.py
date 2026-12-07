"""Review sheets of shape-sweep-recheck.json: one row per (font, query), the query first then the top candidates.

    python3 recheck_sheet.py      → <figures>/sweep-recheck-<n>.png"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from copy_targets import EVID, FIG, FONTS, REPO  # noqa: E402

PX, CELL, PER, ROWS = 150, 170, 6, 9
LABEL = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 13)
CJK = ImageFont.truetype(str(FONTS / 'guji-plane0.ttf'), 22)
res = json.loads((EVID / 'shape-sweep-recheck.json').read_text())
rows = [(f, q, f['top'][q]) for f in res['fonts'] for q in f['top']]
queries = res['queries']
qimg = {Path(q['path']).stem: Image.open(REPO / q['path']).convert('L') for q in queries}
sheets = []
for n in range(0, len(rows), ROWS):
    sheet = Image.new('L', (PER * CELL + CELL, ((len(rows[n:n + ROWS])) * (CELL + 26)) + 6), 255)
    d = ImageDraw.Draw(sheet)
    for r, (f, q, top) in enumerate(rows[n:n + ROWS]):
        y = r * (CELL + 26) + 4
        d.text((4, y + 2), f"{f['font'][5:-4]}  {q}", fill=0, font=LABEL)
        im = qimg[q].copy(); im.thumbnail((CELL - 10, CELL - 10))
        sheet.paste(im, (4, y + 22))
        for i, c in enumerate(top[:PER]):
            x = CELL + i * CELL
            face = ImageFont.truetype(str(FONTS / f['font']), PX)
            d.text((x + 4, y + 2), f"{c['cp']} {c['score']:.2f}", fill=0, font=LABEL)
            tmp = Image.new('L', (200, 200), 255)
            ImageDraw.Draw(tmp).text((100, 100), c['char'], font=face, fill=0, anchor='mm')
            tmp.thumbnail((CELL - 10, CELL - 10))
            sheet.paste(tmp, (x + 4, y + 22))
    out = FIG / f"sweep-recheck-{n // ROWS + 1}.png"
    sheet.save(out)
    sheets.append(out)
print(len(rows), 'rows →', len(sheets), 'sheets')
