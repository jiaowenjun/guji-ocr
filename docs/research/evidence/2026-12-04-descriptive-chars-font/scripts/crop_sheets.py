"""Contact sheets of the cut cells: each target's grey crop beside its mask (x≈3), 9 per sheet.
    python3 crop_sheets.py OUT-PREFIX      → OUT-PREFIX-1.png … (paths printed)
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, SOURCES

CELL, COLS, PER = 250, 3, 9


def main():
    prefix = sys.argv[1]
    for start in range(0, len(TARGETS), PER):
        group = TARGETS[start:start + PER]
        rows = (len(group) + COLS - 1) // COLS
        sheet = Image.new('RGB', (COLS * CELL * 2 + (COLS - 1) * 12, rows * (CELL + 24)), 'white')
        draw = ImageDraw.Draw(sheet)
        for i, t in enumerate(group):
            x, y = (i % COLS) * (CELL * 2 + 12), (i // COLS) * (CELL + 24)
            for j, suffix in enumerate(('scan-original', 'scan-mask')):
                image = Image.open(SOURCES / f"{t['name']}-{suffix}.png").convert('L')
                s = min((CELL - 8) / image.width, (CELL - 8) / image.height)
                image = image.resize((round(image.width * s), round(image.height * s)), Image.LANCZOS)
                sheet.paste(image, (x + j * CELL + 4, y + 24))
            draw.text((x + 4, y + 6), f"{t['key']} {t['name']} {t['ids']}", fill=(0, 0, 200))
        out = Path(f'{prefix}-{start // PER + 1}.png')
        sheet.save(out)
        print(out, sheet.size)


if __name__ == '__main__':
    main()
