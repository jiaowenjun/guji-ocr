#!/usr/bin/env python3
"""Read-only visual evidence for the frame task; no detector or OCR is run.

Run: python3 docs/research/evidence/2026-11-27-frame-visual-task/generate.py
Outputs are documentary figures, NOT geometry annotations or training gold.
"""
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
PAGES = [427, 567, 578, 1137, 1170, 1211, 312, 390, 419, 443, 807, 373]
TITLES = {
    427: 'Dense body / right spine', 567: 'Different top and bottom slopes',
    578: 'Sparse body / internal long rules', 1137: 'Outer thick + inner thin rules',
    1170: 'Sparse body / left spine', 1211: 'Weak body edge beside dense text',
    312: 'Section opening / cropped spine', 390: 'Decorative nested frames',
    419: 'Faint and discontinuous inner rules', 443: 'Right spine / unequal line contrast',
    807: 'Text and book-title boxes near edge', 373: 'Sparse body / slanted side rule',
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def font(size):
    return ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', size)


def main():
    manifest_path = ROOT / 'kangxi-gold/manifest.json'
    manifest = json.loads(manifest_path.read_text())
    images, records = {}, []
    for page in PAGES:
        path = ROOT / f'tools/tests/fixtures/kangxi-{page:04d}.jpg'
        origin = 'repository fixture'
        if not path.exists():
            item = next(e for e in manifest['pages'] if e['page'] == page)
            path = (manifest_path.parent / manifest['images_dir'] / item['image']).resolve()
            origin = 'manifest scan'
        with Image.open(path) as raw:
            images[page] = raw.convert('RGB')
        records.append({'page': page, 'path': str(path), 'source': origin,
                        'sha256': sha(path), 'size': list(images[page].size)})

    for filename, pages in [('overview-body.jpg', PAGES[:6]), ('overview-variants.jpg', PAGES[6:])]:
        canvas = Image.new('RGB', (1260, 1390), '#f5f2ec')
        draw = ImageDraw.Draw(canvas)
        draw.text((18, 12), 'Original scans | visual evidence, not annotations', font=font(25), fill='#243347')
        for i, page in enumerate(pages):
            x, y = 15 + (i % 3) * 415, 55 + (i // 3) * 665
            draw.text((x, y), f'@{page:04d}', font=font(23), fill='#243347')
            draw.text((x, y + 28), TITLES[page], font=font(18), fill='#455369')
            picture = images[page].copy()
            picture.thumbnail((400, 598), Image.Resampling.LANCZOS)
            canvas.paste(picture, (x + (400 - picture.width) // 2, y + 58))
        canvas.save(OUT / filename, quality=93)

    # Inspect original pixels and the result of whole-page long-side resizing.
    # Crops are returned to the same display size; this does not restore lost detail.
    crops = [(1137, (90, 185, 185, 300), 'Double frame / top-left'),
             (1211, (1020, 350, 1080, 550), 'Weak right rule / text nearby')]
    variants = [None, 1280, 960, 640]
    canvas = Image.new('RGB', (1200, 945), '#f5f2ec')
    draw = ImageDraw.Draw(canvas)
    draw.text((20, 12), 'Whole-page resizing: identical crop, equal display scale', font=font(24), fill='#243347')
    for row, (page, box, label) in enumerate(crops):
        raw = images[page]
        y = 55 + row * 410
        draw.text((20, y), f'@{page}  {label}   crop={box}', font=font(20), fill='#243347')
        for col, size in enumerate(variants):
            ratio = 1 if size is None else size / max(raw.size)
            reduced = raw if size is None else raw.resize(
                (round(raw.width * ratio), round(raw.height * ratio)), Image.Resampling.BILINEAR)
            # EXTENT samples the same source-space crop after each whole-page resize.
            rx, ry = reduced.width / raw.width, reduced.height / raw.height
            patch = reduced.transform(((box[2] - box[0]) * 2, (box[3] - box[1]) * 2),
                                      Image.Transform.EXTENT,
                                      (box[0] * rx, box[1] * ry, box[2] * rx, box[3] * ry),
                                      Image.Resampling.NEAREST)
            x = col * 300
            draw.text((x + 20, y + 31), 'Original' if size is None else f'Long side {size}',
                      font=font(21), fill='#243347')
            # The second row uses a 400 px tall crop.
            canvas.paste(patch, (x + (300 - patch.width) // 2, y + 62))
    canvas.save(OUT / 'resolution-crops.png')

    # Approximate explanatory overlays, deliberately not exported as training labels.
    diagrams = [
        {'page': 427, 'side': 'right',
         'body': [(78, 158), (1064, 156), (1071, 1603), (88, 1604)],
         'strip': [(1064, 156), (1129, 156), (1129, 1603), (1071, 1603)],
         'separator': [(1064, 156), (1071, 1603)]},
        {'page': 578, 'side': 'left',
         'body': [(51, 175), (1021, 173), (1027, 1578), (59, 1575)],
         'strip': [(0, 175), (51, 175), (59, 1575), (0, 1575)],
         'separator': [(51, 175), (59, 1575)]},
    ]
    canvas = Image.new('RGB', (1200, 1030), '#f5f2ec')
    draw = ImageDraw.Draw(canvas)
    draw.text((18, 12), 'Exclude the full spine strip; retain blank body space', font=font(27), fill='#243347')
    draw.text((18, 49), 'Blue: body extent   Red: excluded strip   Purple: separator', font=font(22), fill='#243347')
    draw.text((18, 80), 'Approximate explanatory geometry only; NOT annotation gold', font=font(20), fill='#455369')
    for i, spec in enumerate(diagrams):
        raw = images[spec['page']].convert('RGBA')
        layer = Image.new('RGBA', raw.size)
        ink = ImageDraw.Draw(layer)
        ink.polygon(spec['body'], fill=(20, 130, 210, 12), outline=(20, 130, 210, 255), width=5)
        ink.polygon(spec['strip'], fill=(225, 55, 55, 105), outline=(225, 55, 55, 240), width=4)
        ink.line(spec['separator'], fill=(155, 30, 200, 255), width=6)
        picture = Image.alpha_composite(raw, layer).convert('RGB')
        picture.thumbnail((575, 870), Image.Resampling.LANCZOS)
        x = 12 + i * 600
        draw.text((x, 117), f"@{spec['page']}  {spec['side'].capitalize()} spine strip", font=font(24), fill='#243347')
        canvas.paste(picture, (x + (575 - picture.width) // 2, 151))
    canvas.save(OUT / 'fishtail-exclusion.jpg', quality=93)

    # One documented scanline illustrates line width; it is not a page-level estimate.
    gray = images[1211].convert('L')
    profile = [{'y': y, 'gray': gray.getpixel((500, y))} for y in range(105, 145)]
    evidence = {
        'date': '2026-11-27', 'scope': '12 purposively selected scans; not a prevalence survey.',
        'annotation_status': 'No training labels; all crop boxes are documentary viewing windows.',
        'exclusion_diagrams': {'status': 'Approximate illustrative overlays; not reviewed geometry gold.',
                               'samples': diagrams},
        'manifest_sha256': sha(manifest_path), 'generator_sha256': sha(Path(__file__)),
        'pages': records,
        'resolution_demo': {'resize': 'whole-page, long side; PIL bilinear; no padding in displayed crop',
                            'display': 'same crop at 2x original size using nearest sampling',
                            'long_sides': variants,
                            'crops': [{'page': p, 'xyxy': list(b), 'label': l} for p, b, l in crops]},
        'scanline_example': {'page': 1211, 'x': 500, 'gray_profile': profile,
                             'threshold': 140, 'outer_run_y_inclusive': [115, 125],
                             'inner_run_y_inclusive': [134, 136],
                             'caution': 'Local thresholded runs only; not geometric gold or whole-book line statistics.'},
    }
    (OUT / 'samples.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n')
    for name in ['overview-body.jpg', 'overview-variants.jpg', 'resolution-crops.png', 'fishtail-exclusion.jpg']:
        print(name, Image.open(OUT / name).size)


if __name__ == '__main__':
    main()
