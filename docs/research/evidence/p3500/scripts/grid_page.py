# -*- coding: utf-8 -*-
"""The page grid of this event from the production detector, computed on the original scan with no disk cache, as the
2026-12-07／08 events kept theirs (grid-3065.json, grid-3209.json); plus an overview figure with the bands numbered from
the right at 0 and the large rows marked, to find the entry and the cell on.

    var/venvs/scan-grid/bin/python grid_page.py
Writes <event>/grid-3500.json and figures/p3500/overview.png."""
import json
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, PAGE_IMAGE, T  # noqa: E402

sys.path.insert(0, '/Users/jwj/workspace/guji-ocr/tools/dataset')
import scan_grid  # noqa: E402


def main():
    assert PAGE_IMAGE.is_file(), PAGE_IMAGE
    t0 = time.time()
    grid = scan_grid.scan_grid({'page': T['page'], 'source': 'original'}, cache=None)
    assert grid['ok'] and grid['source']['kind'] == 'original', grid.get('source')
    (EVID / 'grid-3500.json').write_text(json.dumps(grid, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('bands', len(grid['bands']), '| large rows (from the right at 0):', grid['large_rows'], '| centered:', grid['centered_rows'], '| blank cells', len(grid['blank_cells']), f'| {time.time() - t0:.1f} s')
    for i, (b, rows) in enumerate(zip(grid['bands'], grid['large_rows'])):
        print(f'  band {i}: x {b[0]:.0f}–{b[2]:.0f}, y {b[1]:.0f}–{b[3]:.0f} | large rows {rows}')
    image = Image.open(PAGE_IMAGE).convert('RGB')
    d = ImageDraw.Draw(image)
    for i, (b, rows) in enumerate(zip(grid['bands'], grid['large_rows'])):
        d.rectangle(b, outline=(0, 120, 255), width=3)
        d.text((b[0] + 12, b[1] + 12), str(i), fill=(0, 90, 255))
        n = 22
        h = (b[3] - b[1]) / n
        for r in rows:
            d.rectangle([b[0], b[1] + r * h, b[2], b[1] + (r + 2) * h], outline=(255, 0, 0), width=5)
    image = image.resize((image.width // 3, image.height // 3), Image.LANCZOS)
    FIG.mkdir(parents=True, exist_ok=True)
    image.save(FIG / 'overview.png')
    print('overview.png', image.size)


if __name__ == '__main__':
    main()
