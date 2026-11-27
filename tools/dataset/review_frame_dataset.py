#!/usr/bin/env python3
"""Render explicitly selected frame candidates for visual review (no decisions)."""
import argparse
import json
from pathlib import Path
from PIL import Image, ImageDraw


def render(rows, images, output, prefix):
    output.mkdir(parents=True, exist_ok=True)
    for start in range(0, len(rows), 8):
        sheet = Image.new('RGB', (1600, 1320), '#eeeeee')
        pen = ImageDraw.Draw(sheet)
        for i, row in enumerate(rows[start:start+8]):
            x, y = (i % 4)*400, (i // 4)*660
            original = Image.open(images/row['image']).convert('RGB')
            preview = original.copy()
            quad = row.get('body_quad')
            if quad:
                points = [tuple(p) for p in quad]
                ImageDraw.Draw(preview).line(points+[points[0]], fill='#008bd1', width=4)
            preview.thumbnail((388, 520))
            sheet.paste(preview, (x+6, y+34))
            label = f"@{row['page']} {row.get('spine_side', '')} {','.join(row.get('issues', [])) or 'OK'}"
            pen.text((x+6, y+6), label[:53], fill='black', font_size=16)
            if quad:
                for j, (cx, cy) in enumerate(quad):
                    cx, cy = round(cx), round(cy)
                    tile = original.crop((cx-32, cy-32, cx+32, cy+32)).resize((96, 96))
                    d = ImageDraw.Draw(tile)
                    d.line((42, 48, 54, 48), fill='red')
                    d.line((48, 42, 48, 54), fill='red')
                    sheet.paste(tile, (x+j*99, y+558))
        sheet.save(output/f'{prefix}-{start//8:02d}.jpg', quality=92)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--annotations', type=Path, required=True)
    p.add_argument('--images', type=Path, required=True)
    p.add_argument('--pages', required=True, help='Comma separated explicit page IDs')
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--prefix', default='review')
    a = p.parse_args()
    lookup = {r['page']: r for r in json.loads(a.annotations.read_text())['pages']}
    render([lookup[int(n)] for n in a.pages.split(',')], a.images, a.output, a.prefix)
