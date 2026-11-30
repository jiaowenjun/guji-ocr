#!/usr/bin/env python3
"""Same-form search before a replenishment: sweep whole fonts against query images.

The ruler is the patcher's own (guji_pua_patch.norm_ink + chamfer), so a candidate and the
insertion gate are measured alike. guji_font_shape_search.py keeps the 2026-11-18 @373
audit's 64-grid numbers; that grid ranks solid symbols first for sparse targets.

    python3 tools/fonts/guji_font_sweep.py QUERY.png [--donor CHAR ...] \\
        --output OUT.json [--font PATH ...] [--top 20] [--sheet PREFIX] [--jobs 3]

A query is dark ink on light paper: a scan, a donor character (--donor renders it from
whichever small font maps it), or the first rough composition rendered into a scratch copy
of a font. Every font is rendered once and scored against every query.
A ranking is neither an identification nor proof of absence: each listed candidate has to
be reviewed at large size, part by part, against the target (docs/font-replenishment-spec.md §3.1).
"""
import argparse
import hashlib
import json
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from fontTools.ttLib import TTFont
from scipy import ndimage

from guji_pua_patch import norm_ink

ROOT = Path(__file__).resolve().parents[2]
SMALL_FONTS = [ROOT / 'apps/guji-preview-grid/public/fonts' / name
               for name in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')]
# The generators' rendering for calibration: a 220 px glyph on a 440 canvas, ink below 128.
FONT_PX, CANVAS_PX = 220, 440
MIN_CP = 0x2E80
# Review sheets: a glyph's long side in pixels, and candidates per page.
TILE, PER_ROW = 380, 4


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def relative(path):
    path = Path(path).resolve()
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def codepoint(cp):
    return f'U+{cp:04X}' if cp <= 0xFFFF else f'U+{cp:X}'


def flatten(image):
    """Gray on white paper: a transparent background is paper, not ink."""
    if image.mode in ('RGBA', 'LA') or (image.mode == 'P' and 'transparency' in image.info):
        paper = Image.new('RGBA', image.size, (255, 255, 255, 255))
        return Image.alpha_composite(paper, image.convert('RGBA')).convert('L')
    return image.convert('L')


def ink_mask(image):
    """Ink is gray below 128, the threshold the generators use for their scan masks."""
    mask = np.asarray(image.convert('L')) < 128
    if not mask.any():
        raise ValueError('query has no ink')
    ys, xs = np.nonzero(mask)
    return mask, [int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)]


def render(cp, face):
    image = Image.new('L', (CANVAS_PX, CANVAS_PX), 255)
    ImageDraw.Draw(image).text((44, 44), chr(cp), font=face, fill=0)
    return image


def image_query(name, path):
    """([name, mask, ink box, provenance], image) for a query image."""
    image = flatten(Image.open(path))
    mask, box = ink_mask(image)
    return [name, norm_ink(mask), box, {'path': relative(path), 'sha256': sha256(path)}], image


def donor_query(char, fonts):
    """A whole character that carries the target or most of it: the first font that maps it
    renders the query."""
    cp = ord(char)
    for font in fonts:
        with TTFont(font, lazy=True) as opened:
            if cp in opened.getBestCmap():
                break
    else:
        raise ValueError(f'{codepoint(cp)} is in none of the small fonts')
    image = render(cp, ImageFont.truetype(str(font), FONT_PX))
    mask, box = ink_mask(image)
    return [f'donor-{codepoint(cp)}', norm_ink(mask), box, {'char': char, 'font': relative(font)}], image


def sweep_font(path, queries, top):
    """Score every mapped code point from MIN_CP up against every query; blank glyphs are
    counted, not ranked."""
    started = time.time()
    with TTFont(path, lazy=True) as font:
        cmap = font.getBestCmap()
    face = ImageFont.truetype(str(path), FONT_PX)
    fields = [ndimage.distance_transform_edt(~query[1]) for query in queries]
    rows = [[] for _ in queries]
    blank = 0
    for cp in sorted(cmap):
        if cp < MIN_CP:
            continue
        ink = np.asarray(render(cp, face)) < 128
        if not ink.any():
            blank += 1
            continue
        norm = norm_ink(ink)
        # The patcher's chamfer(norm, query), with each distance field computed once.
        distance = ndimage.distance_transform_edt(~norm)
        for index, query in enumerate(queries):
            rows[index].append({'cp': cp, 'glyph': cmap[cp],
                                'score': 0.5 * (distance[query[1]].mean() + fields[index][norm].mean())})
    kept = [sorted(group, key=lambda row: (row['score'], row['cp']))[:top] for group in rows]
    entry = {'font': Path(path).name, 'path': relative(path), 'sha256': sha256(path),
             'swept': len(rows[0]), 'blank': blank, 'seconds': round(time.time() - started, 1),
             'top': {query[0]: [{'cp': codepoint(row['cp']), 'char': chr(row['cp']), 'glyph': row['glyph'],
                                 'score': round(row['score'], 4)} for row in group]
                     for query, group in zip(queries, kept)}}
    return entry, kept


def fit(image, side=TILE):
    """Crop to the ink, keep a white margin and scale so the long side is `side` pixels."""
    image = ImageOps.expand(image.convert('L'), border=20, fill=255)
    ys, xs = np.nonzero(np.asarray(image) < 128)
    crop = image.crop((xs.min() - 20, ys.min() - 20, xs.max() + 21, ys.max() + 21))
    scale = side / max(crop.size)
    return crop.resize((round(crop.width * scale), round(crop.height * scale)), Image.LANCZOS)


def write_sheets(prefix, query_image, font_path, name, rows):
    """One page per PER_ROW candidates; the query leads every page so nothing is judged
    from a thumbnail alone."""
    label = ImageFont.load_default(size=22)
    pages = []
    query_tile = fit(query_image)
    face = ImageFont.truetype(str(font_path), FONT_PX * 2)
    for start in range(0, len(rows), PER_ROW):
        tiles = [('query', query_tile)]
        for row in rows[start:start + PER_ROW]:
            image = Image.new('L', (CANVAS_PX * 2, CANVAS_PX * 2), 255)
            ImageDraw.Draw(image).text((CANVAS_PX // 2, CANVAS_PX // 2), chr(row['cp']), font=face, fill=0)
            tiles.append((f"{codepoint(row['cp'])}  {row['score']:.2f}", fit(image)))
        sheet = Image.new('RGB', (sum(t.width for _, t in tiles) + 30 * (len(tiles) + 1), TILE + 70), '#f8f6f1')
        draw = ImageDraw.Draw(sheet)
        x = 30
        for text, tile in tiles:
            sheet.paste(tile.convert('RGB'), (x, 50))
            draw.text((x + tile.width // 2, 25), text, font=label, fill='#111', anchor='mm')
            x += tile.width + 30
        page = Path(f'{prefix}-{Path(font_path).stem}-{name}-{start // PER_ROW + 1}.png')
        page.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(page)
        pages.append(relative(page))
    return pages


def sweep_one(args):
    """Process-pool entry: one font, every query."""
    return sweep_font(*args)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('query', type=Path, nargs='*', help='query image(s), dark ink on light paper')
    parser.add_argument('--donor', action='append', default=[], metavar='CHAR',
                        help='whole character that carries the target; repeatable')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--font', action='append', type=Path, help='default: the three small fonts')
    parser.add_argument('--top', type=int, default=20, help='candidates kept per font and query (default 20)')
    parser.add_argument('--sheet', type=Path, help='review sheets PREFIX-<font>-<query>-<n>.png, the query leading every page')
    parser.add_argument('--jobs', type=int, default=3, help='fonts scored at once (default 3)')
    args = parser.parse_args(argv)
    if args.top < 1:
        parser.error('--top must be at least 1')
    if not args.query and not args.donor:
        parser.error('give at least one query image or --donor')
    fonts = [Path(f) for f in (args.font or SMALL_FONTS)]
    # A donor may live in a font outside the sweep (checkpoint A sweeps planef alone).
    images = [image_query(path.stem, path) for path in args.query] + [donor_query(char, fonts + SMALL_FONTS) for char in args.donor]
    queries = [record for record, _ in images]
    sources = {record[0]: image for record, image in images}
    names = [query[0] for query in queries]
    if len(set(names)) != len(names):
        parser.error(f'query names repeat: {names}')
    started = time.time()
    jobs = [(str(f), queries, args.top) for f in fonts]
    if args.jobs > 1 and len(fonts) > 1:
        with ProcessPoolExecutor(max_workers=min(args.jobs, len(fonts))) as pool:
            results = list(pool.map(sweep_one, jobs))
    else:
        results = [sweep_one(job) for job in jobs]
    sheets = []
    if args.sheet:
        for (entry, kept), font in zip(results, fonts):
            for query, group in zip(queries, kept):
                if group:
                    sheets += write_sheets(args.sheet, sources[query[0]], font, query[0], group)
    result = {
        'tool': relative(__file__), 'tool_sha256': sha256(__file__),
        'generated_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'ruler': {'ink': 'guji_pua_patch.norm_ink (128 grid, long side 120, centred)',
                  'distance': 'guji_pua_patch.chamfer',
                  'render': {'font_px': FONT_PX, 'canvas_px': CANVAS_PX, 'ink_below': 128},
                  'from_codepoint': codepoint(MIN_CP)},
        'queries': [{'name': query[0], 'ink_box': query[2], **query[3]} for query in queries],
        'fonts': [entry for entry, _ in results],
        'review_sheets': sheets,
        'seconds': round(time.time() - started, 1),
        'note': ('A ranking only. Each listed candidate needs review at large size, part by part, '
                 'against the target; an empty result is "not found in this sweep", never proof of absence.'),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    for entry, _ in results:
        for name, group in entry['top'].items():
            print('{} [{}]: {} glyphs | {}'.format(
                entry['font'], name, entry['swept'], ' | '.join(f"{row['cp']} {row['score']:.2f}" for row in group[:6])), flush=True)


if __name__ == '__main__':
    main()
