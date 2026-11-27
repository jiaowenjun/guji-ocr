#!/usr/bin/env python3
"""Reproduce the documentation's scan overlays without reading/writing OCR caches.

Run from any directory. Page 602 is resolved through the dataset manifest;
the other pages use repository fixtures. Outputs stay beside this script.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tools/dataset'))
import scan_grid


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def font(size):
    for name in ('/System/Library/Fonts/Supplemental/Arial.ttf', 'DejaVuSans.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def overlay(image, result):
    layer = Image.new('RGBA', image.size)
    draw = ImageDraw.Draw(layer)
    for cell in result['blank_cells']:
        l, t, r, b = result['bands'][cell['band']]
        w, h = (r - l) / 2, (b - t) / 24
        x, y = l + cell['col'] * w, t + cell['row'] * h
        draw.rectangle((x, y, x + w, y + h), fill=(20, 160, 75, 64))
    for i, (l, t, r, b) in enumerate(result['bands']):
        h = (b - t) / 24
        for key, color in (('large_rows', (240, 155, 20, 45)),
                           ('centered_rows', (142, 65, 180, 58))):
            for row in result[key][i]:
                draw.rectangle((l, t + row * h, r, t + (row + 1) * h), fill=color)
        for row in range(25):
            draw.line((l, t + row * h, r, t + row * h), fill=(35, 100, 190, 100), width=1)
        draw.line(((l + r) / 2, t, (l + r) / 2, b), fill=(35, 100, 190, 120), width=2)
        draw.rectangle((l, t, r, b), outline=(35, 100, 190, 220), width=3)
    for ring in result['rings']:
        x, y, radius = ring['x'], ring['y'], ring['r']
        draw.ellipse((x - radius, y - radius, x + radius, y + radius),
                     outline=(205, 35, 50, 255), width=5)
    return Image.alpha_composite(image.convert('RGBA'), layer).convert('RGB')


def main():
    manifest = json.loads(scan_grid.MANIFEST.read_text())
    samples, pictures = [], []
    names = {567: 'Independent top / bottom slopes', 578: 'Sparse page: full-width lattice',
             427: 'Blank cells and protected rows', 602: 'Circled labels, including faint ink'}
    for page in (567, 578, 427, 602):
        if page == 602:
            entry = next(e for e in manifest['pages'] if e['page'] == page)
            path = (scan_grid.MANIFEST.parent / manifest['images_dir'] / entry['image']).resolve()
        else:
            path = ROOT / f'tools/tests/fixtures/kangxi-{page:04d}.jpg'
        result = scan_grid.scan_grid({'page': page, 'rings': True}, image=path)
        with Image.open(path) as raw:
            image = raw.convert('RGB')
        detected = scan_grid.detect_grid((np.asarray(image.convert('L')) < scan_grid.segmentation.DARK_THR).astype(float))
        samples.append({'page': page, 'input': str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
                        'sha256': digest(path), 'frame': detected, 'result': result})
        pictures.append((page, overlay(image, result)))
        print(json.dumps({'page': page, 'blank_cells': len(result['blank_cells']),
                          'rings': [r['label'] for r in result['rings']],
                          'frame': detected['block'], 'lines_evidence': detected['lines_evidence']}, ensure_ascii=False))

    canvas = Image.new('RGB', (1280, 2110), '#f8fafc')
    draw = ImageDraw.Draw(canvas)
    draw.text((24, 16), 'Kangxi scan recognition | current working tree | 2026-11-27', font=font(25), fill='#162235')
    for i, (label, color) in enumerate((('Grid', '#2364be'), ('Blank', '#149f4b'),
                                       ('Large rows', '#cf8914'), ('Centered rows', '#8e41b4'), ('Rings', '#cd2332'))):
        x = 24 + i * 247
        draw.rectangle((x, 58, x + 18, 76), fill=color)
        draw.text((x + 25, 54), label, font=font(20), fill='#26354a')
    for i, (page, picture) in enumerate(pictures):
        x, y = 24 + (i % 2) * 630, 102 + (i // 2) * 995
        draw.text((x, y), f'@{page}  {names[page]}', font=font(21), fill='#162235')
        picture.thumbnail((606, 940), Image.Resampling.LANCZOS)
        canvas.paste(picture, (x + (606 - picture.width) // 2, y + 38))
    canvas.save(OUT / 'overview.jpg', quality=90)
    labels = json.loads(scan_grid.ocr_scan.RING_LABEL_FILE.read_text())['labels']
    report = {'date': '2026-11-27', 'basis_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
              'scope': 'Working tree, including pre-existing uncommitted detector edits; no cache; no transcription input.',
              'libraries': scan_grid.LIBRARIES, 'algorithm': scan_grid.algorithm_digest(),
              'sources': {str(p.relative_to(ROOT)): digest(p) for p in scan_grid.SOURCES},
              'template_count': len(labels), 'template_labels': dict(Counter(label for label, _ in labels)),
              'samples': samples}
    (OUT / 'samples.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
