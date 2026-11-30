#!/usr/bin/env python3
"""Run an independent image-only pixel audit on a frozen training-label sample.

The locator output is a triage aid only; visual review remains necessary and no
coordinates are promoted or written back into the training annotations.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from audit_frame_geometry import ROOT, locate, sha


def render_priority(rows, images, out):
    scored = [row for row in rows if row.get('pixel_audit', {}).get('status') == 'proposal']
    chosen = sorted(scored, key=lambda row: row['pixel_audit']['max_corner_delta_px'], reverse=True)[:12]
    tile_w, tile_h = 420, 690
    canvas = Image.new('RGB', (tile_w*3, tile_h*4+34), '#f3f1ed')
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 18)
    except OSError:
        font = ImageFont.load_default()
    draw.text((10, 8), 'Blue: current training label | Orange: independent pixel proposal (not gold)', fill='#222', font=font)
    for i, row in enumerate(chosen):
        image = Image.open(images / row['image']).convert('RGB')
        width, height = image.size
        q = row['body_quad']
        p = row['pixel_audit']['body_quad']
        for quad, color in ((q, '#1683e6'), (p, '#f07818')):
            points = [tuple(point) for point in quad]
            ImageDraw.Draw(image).line(points + [points[0]], fill=color, width=5)
            for x, y in points:
                ImageDraw.Draw(image).ellipse((x-5, y-5, x+5, y+5), fill=color)
        image.thumbnail((tile_w-16, tile_h-64), Image.Resampling.LANCZOS)
        x = (i % 3)*tile_w + 8
        y = (i // 3)*tile_h + 34
        audit = row['pixel_audit']
        draw.text((x, y-20), f'@{row["page"]} {row["spine_side"]} | Δmax {audit["max_corner_delta_px"]:.1f}px | {audit["priority"]}',
                  fill='#222', font=font)
        canvas.paste(image, (x, y))
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, quality=94)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--batch', type=Path, default=ROOT/'datasets/kangxi-gold/frame-training-audit-v1/annotations.json')
    parser.add_argument('--output', type=Path, default=ROOT/'datasets/kangxi-gold/frame-training-audit-v1/pixel-audit')
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError('Use a new pixel-audit output directory')
    package = json.loads(args.batch.read_text())
    original_path = ROOT/'datasets/kangxi-gold/frame-full-v1/annotations.json'
    if package.get('source_annotations_sha256') != sha(original_path):
        raise ValueError('Training labels changed after the sample was frozen')
    original = json.loads(original_path.read_text())
    source_rows = {row['page']: row for row in original['pages']}
    manifest = json.loads((ROOT/'datasets/kangxi-gold/manifest.json').read_text())
    images = (ROOT/'datasets/kangxi-gold'/manifest['images_dir']).resolve()
    if not images.is_dir():
        images = Path(manifest['images_dir']).resolve()
    rows = []
    for sample in package['pages']:
        source = source_rows.get(sample['page'])
        if (source is None or source['split'] != 'train' or sample.get('training_allowed') is not False or
                source['body_quad'] != sample['body_quad'] or source['image_sha256'] != sample['image_sha256']):
            raise ValueError(f'Invalid or changed audit page: {sample["page"]}')
        image_path = images / sample['image']
        if sha(image_path) != sample['image_sha256']:
            raise ValueError(f'Image hash mismatch: {sample["page"]}')
        row = dict(sample)
        gray = np.asarray(Image.open(image_path).convert('L'))
        try:
            audit = locate(gray)
            corner = np.linalg.norm(np.asarray(audit['body_quad'])-np.asarray(sample['body_quad']), axis=1)
            side_agrees = audit['spine_side'] == sample['spine_side']
            maximum = float(corner.max())
            if not side_agrees or maximum >= 6:
                priority = 'high'
            elif maximum >= 3 or audit['flags']:
                priority = 'medium'
            else:
                priority = 'low'
            row['pixel_audit'] = {
                'status': 'proposal', 'body_quad': audit['body_quad'], 'spine_side': audit['spine_side'],
                'spine_side_agrees': side_agrees,
                'corner_delta_px': np.round(corner, 3).tolist(), 'mean_corner_delta_px': float(corner.mean()),
                'max_corner_delta_px': maximum, 'flags': audit['flags'],
                'corner_threshold_spread_px': audit['corner_threshold_spread_px'],
                'edge_chord_residual_p95_px': audit['edge_chord_residual_p95_px'],
                'priority': priority,
                'priority_policy': 'Triage only: high for side mismatch or max corner delta >=6px; medium for delta >=3px or pixel-fit flags; low otherwise.',
            }
        except ValueError as error:
            row['pixel_audit'] = {'status': 'failed', 'error': str(error), 'priority': 'high',
                                  'priority_policy': 'A failed independent locator is high-priority for visual review.'}
        rows.append(row)
        print(json.dumps({'page': row['page'], 'status': row['pixel_audit']['status'],
                          'priority': row['pixel_audit']['priority'],
                          'max_corner_delta_px': row['pixel_audit'].get('max_corner_delta_px'),
                          'side_agrees': row['pixel_audit'].get('spine_side_agrees'),
                          'flags': row['pixel_audit'].get('flags', []),
                          'error': row['pixel_audit'].get('error')}, ensure_ascii=False), flush=True)

    args.output.mkdir(parents=True)
    summaries = {}
    for priority in ('high', 'medium', 'low'):
        chosen = [row for row in rows if row['pixel_audit']['priority'] == priority]
        summaries[priority] = {'pages': len(chosen), 'page_numbers': [row['page'] for row in chosen]}
    report = {
        'schema_version': 1,
        'scope': 'train-only label QA sample',
        'batch_annotations_sha256': sha(args.batch),
        'source_annotations_sha256': package['source_annotations_sha256'],
        'auditor_sha256': sha(__file__),
        'locator_sha256': sha(ROOT/'tools/dataset/audit_frame_geometry.py'),
        'quality': 'Independent pixel proposals for prioritizing human review; not ground truth and not used to change labels.',
        'thresholds': [90, 120, 150],
        'triage': summaries,
        'pages': rows,
    }
    (args.output/'audit.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+'\n')
    render_priority(rows, images, args.output/'priority-pages.png')
    print(json.dumps(summaries, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
