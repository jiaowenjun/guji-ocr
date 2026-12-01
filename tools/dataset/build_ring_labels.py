#!/usr/bin/env python3
"""Rebuild ring-labels.json: crops of circled labels paired with the labels transcribed on the
dataset's proofread pages.

Rings come in reading order and so do the transcribed #(X) tokens, so on a page the n-th ring
carries the n-th label. Pages whose counts differ are skipped: nothing says which ring is which.
The set is what the proofreading interface reads labels with, so rerun this after proofreading
pages with labels it does not know yet.

The scan goes over the pages twice. A dense label such as 増 is only kept when its glyph is
recognised, so it cannot get into the first set: that one is built from the labels that pass on
their margins alone, and the second pass, reading with it, adds the rest.

usage: build_ring_labels.py [--out PATH]
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from multiprocessing import Pool
from pathlib import Path
import re
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ocr_scan import RING_LABEL_FILE, _unit, detect_rings, load_ring_labels, ring_label_vector  # noqa: E402
from scan_grid import MANIFEST, band_boxes  # noqa: E402

PROOFREAD = ('first', 'final')
CIRCLED = re.compile(r'#\(([^#()\s]{1,3})\)?|\(([^#()\s]{1,3})\)')
KNOWN = re.compile(r'增|古|[一二三四五六七八九十]{1,3}')
SIMILAR_FLOOR = .72   # ocr_scan.RING_LABEL_FLOOR: below it a crop does not count as read


def transcribed(source):
    """Circled labels of a .gj page in reading order, or None when one is not a page label."""
    labels = []
    for line in source.splitlines():
        if line.startswith('//'):
            continue
        for match in CIRCLED.finditer(line):
            label = match.group(1) or match.group(2)
            if not KNOWN.fullmatch(label):
                return None
            labels.append(label)
    return labels


def collect(job):
    page, image, source, templates = job
    try:
        with Image.open(image) as scan:
            width, height = scan.size
            gray = np.asarray(scan.convert('L'))
        rings = detect_rings(gray, band_boxes(gray, width, height), templates)
    except Exception:  # noqa: BLE001 - pages without a measured frame have no labels to collect
        return page, None
    labels = transcribed(source)
    if labels is None or len(labels) != len(rings):
        return page, None
    return page, [(label, ring_label_vector(gray, ring)) for label, ring in zip(labels, rings)]


def gather(jobs, out, templates):
    """One pass over the pages; writes the template file and returns its rows (label, page, vector)."""
    with Pool(4) as pool:
        found = dict(pool.map(collect, [(job[0], job[1], job[2], templates) for job in jobs], chunksize=4))
    used = {page: items for page, items in found.items() if items}
    rows = [(label, page, vector) for page, items in used.items() for label, vector in items]
    encoded = [[label, ''.join(f'{round(int(v) * 15 / 255):x}' for v in vector.ravel())] for label, _, vector in rows]
    Path(out).write_text(json.dumps({'labels': encoded}, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    return rows, sorted(page for page, items in found.items() if not items)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=RING_LABEL_FILE)
    args = parser.parse_args()
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    images = (MANIFEST.parent / manifest['images_dir']).resolve()
    root = MANIFEST.parent
    jobs = [(entry['page'], images / entry['image'], (root / 'annotations' / entry['annotations']['gj']).read_text(encoding='utf-8'))
            for entry in manifest['pages'] if entry.get('status') in PROOFREAD and entry.get('annotations', {}).get('gj')]
    gather(jobs, args.out, None)
    rows, skipped = gather(jobs, args.out, load_ring_labels(args.out))
    labels = [label for label, _, _ in rows]
    vectors = np.stack([_unit(vector) for _, _, vector in rows])
    # Leave one page out: every crop is classified by the crops of the other pages only.
    read = wrong = 0
    confusions = Counter()
    for k, (label, page, _) in enumerate(rows):
        best = max(((i, float(vectors[i] @ vectors[k])) for i, (__, p, _) in enumerate(rows) if p != page),
                   key=lambda pair: pair[1])
        if best[1] < SIMILAR_FLOOR:
            continue
        read += 1
        if labels[best[0]] != label:
            wrong += 1
            confusions[(label, labels[best[0]])] += 1
    print(f'{len(rows)} crops from {len({page for _, page, _ in rows})} pages: {dict(Counter(labels).most_common())}')
    print(f'skipped {len(skipped)} pages (no frame, no labels, or ring count differs): {skipped}')
    print(f'leave-one-page-out: {read} of {len(rows)} read above the floor '
          f'({100 * read / max(1, len(rows)):.1f}%), {wrong} of those wrong {dict(confusions) or ""}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
