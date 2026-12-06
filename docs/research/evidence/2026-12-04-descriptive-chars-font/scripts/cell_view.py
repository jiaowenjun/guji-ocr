"""Diagnostic: cells with context, the survey's cell box (red) and the inset used for the crops (green).
    python3 cell_view.py OUT.png page [page …]
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, BY_KEY

RAW = Path('/Volumes/WD-2T/guji-ocr')
INSET, M, S = 0.06, 24, 6


def main():
    out = Path(sys.argv[1])
    keys = sys.argv[2:] or [t['key'] for t in TARGETS]
    tiles = []
    for key in keys:
        t = BY_KEY[key]
        image = Image.open(RAW / t['image']).convert('L')
        x0, y0, x1, y1 = t['pixel_box']
        c = image.crop((x0 - M, y0 - M, x1 + M, y1 + M))
        c = c.resize((c.width * S, c.height * S), Image.NEAREST).convert('RGB')
        d = ImageDraw.Draw(c)
        w, h = (x1 - x0), (y1 - y0)
        d.rectangle([M * S, M * S, (M + w) * S, (M + h) * S], outline=(255, 0, 0))
        dx, dy = round(w * INSET), round(h * INSET)
        d.rectangle([(M + dx) * S, (M + dy) * S, (M + w - dx) * S, (M + h - dy) * S], outline=(0, 160, 0))
        d.text((4, 4), f"{key} {t['ids']}", fill=(0, 0, 255))
        tiles.append(c)
    per_row = min(len(tiles), 8)
    rows = [tiles[i:i + per_row] for i in range(0, len(tiles), per_row)]
    W = max(sum(c.width for c in row) + 10 * len(row) for row in rows)
    sheet = Image.new('RGB', (W, sum(max(c.height for c in row) + 10 for row in rows)), 'white')
    y = 0
    for row in rows:
        x = 0
        for c in row:
            sheet.paste(c, (x, y))
            x += c.width + 10
        y += max(c.height for c in row) + 10
    sheet.save(out)
    print(out, sheet.size)


if __name__ == '__main__':
    main()
