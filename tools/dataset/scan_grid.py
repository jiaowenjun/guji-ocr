#!/usr/bin/env python3
"""Preview grid geometry, read-only. stdin: {page, rings?}.

Uses scan evidence and a fixed 24-row lattice, independent of edited text. Returns the
eight full band mappings and image-detected blank small cells, never text boxes. With
``rings``, also the circled labels found in the scan, each with its nearest-template label
(an unread one with the similarity of every known label instead).

The CLI (the proofreading app's ``/dataset/scan-grid``) keeps each page's result in
``paths.SCAN_GRID_CACHE_DIR`` and measures a page again only when its scan's bytes or the
detector have changed. ``scan_grid()`` itself measures every time unless it is given
``cache``: nothing measured with patched detectors may be stored or served.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paths  # noqa: E402

import ocr_scan
from ocr_scan import detect_blank_cells, detect_grid, detect_rings, fit_vertical, load_ring_labels, protected_rows, segmentation

MANIFEST = Path(__file__).resolve().parents[2] / 'kangxi-gold' / 'manifest.json'


def band_boxes(gray, width, height):
    """The eight fitted band boxes of a scan, rightmost first; each to its own top edge and row pitch."""
    dark = (gray < segmentation.DARK_THR).astype(float)
    detected = detect_grid(dark)
    _, top, _, bottom = detected['block']
    boxes = []
    glyphs = [{'grid_bbox': [0, row, 1, row + 1]} for row in range(24)]
    for major in detected['majors']:
        band_top, band_bottom = major.get('y1', top), major.get('y2', bottom)
        pitch = (band_bottom - band_top) / 24
        # An empty scan has no phase evidence; retain its measured frame.
        x1, x2 = max(0, round(major['x1'])), min(width, round(major['x2']))
        targets = glyphs if dark[max(0, int(band_top)):min(height, int(np.ceil(band_bottom))), x1:x2].any() else []
        bt, bp, _ = fit_vertical(dark, targets, major['x1'], major['x2'], band_top, pitch, 24)
        boxes.append([major['x1'], bt, major['x2'], bt + 24 * bp])
    return boxes


# What a stored result depends on besides the scan: the detector sources, the label templates and
# the numerical libraries. Each stored result carries the digest of these, so none outlives the code
# that produced it and no version number has to be bumped by hand.
SOURCES = (Path(__file__).resolve(), Path(ocr_scan.__file__).resolve(),
           Path(ocr_scan.segmentation.__file__).resolve(), ocr_scan.RING_LABEL_FILE)
LIBRARIES = f'numpy {np.__version__} / Pillow {Image.__version__}'
KEYS = ('ok', 'width', 'height', 'bands', 'blank_cells', 'large_rows', 'centered_rows')


def _file_digest(path):
    """sha256 of a file's bytes."""
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def algorithm_digest():
    """Changes whenever a detector source, the label templates or a library version does."""
    digest = hashlib.sha256(LIBRARIES.encode())
    for source in SOURCES:
        # No template file is one state of the detector, not an error.
        digest.update(_file_digest(source).encode() if source.is_file() else b'absent')
    return digest.hexdigest()


def _stored(cache, page, sha, algorithm):
    """The stored result of this scan under this algorithm, else None. It has no ``rings`` when
    they were never asked for. A damaged or foreign file reads as None."""
    try:
        stored = json.loads((cache / f'{page:04d}.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    result = stored.get('result') if isinstance(stored, dict) else None
    if (not isinstance(result, dict) or stored.get('page') != page or stored.get('sha256') != sha
            or stored.get('algorithm') != algorithm or not all(key in result for key in KEYS)):
        return None
    if not isinstance(result.get('rings'), list):
        result.pop('rings', None)
    return result


def _store(cache, page, sha, algorithm, result):
    """Keep a result for later requests. Best effort: a cache that cannot be written costs
    nothing but the next measurement."""
    try:
        cache.mkdir(parents=True, exist_ok=True)
        target = cache / f'{page:04d}.json'
        tmp = target.with_name(f'.{target.name}.{os.getpid()}.tmp')
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump({'page': page, 'sha256': sha, 'algorithm': algorithm, 'result': result},
                          f, ensure_ascii=False)
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
    except OSError:
        pass


def scan_grid(request, manifest_path=MANIFEST, cache=None, image=None):
    """``image`` names the scan file itself, for a page the manifest does not list yet: the add
    pipeline warms the next page's cache while the proofreader works on the current one. Without
    it the page is looked up in the manifest as before."""
    page = request.get('page')
    if type(page) is not int or not 1 <= page <= 7738:
        raise ValueError('原图字格页码无效')

    if image is None:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        entry = next((e for e in manifest['pages'] if e['page'] == page), None)
        if entry is None:
            raise ValueError(f'页码不在数据集内：{page}')
        images_dir = (manifest_path.parent / manifest['images_dir']).resolve()
        image_path = (images_dir / entry['image']).resolve()
        if not image_path.is_relative_to(images_dir):
            raise ValueError('扫描图路径不在数据集内')
    else:
        image_path = Path(image).resolve()
    rings = bool(request.get('rings'))
    stored = None
    if cache is not None:
        sha, algorithm = _file_digest(image_path), algorithm_digest()
        stored = _stored(cache, page, sha, algorithm)
        if stored is not None and (not rings or 'rings' in stored):
            return {key: value for key, value in stored.items() if rings or key != 'rings'}
    with Image.open(image_path) as image:
        width, height = image.size
        gray = np.asarray(image.convert('L'))
    if stored is None:
        boxes = band_boxes(gray, width, height)
        protected = protected_rows(gray, boxes)
        result = {'ok': True, 'width': width, 'height': height, 'bands': boxes,
                  'blank_cells': detect_blank_cells(gray, boxes, protected),
                  # 字头/居中标签所在行：阅读序对齐的锚点，只来自原图墨迹。
                  'large_rows': [rows['large'] for rows in protected],
                  'centered_rows': [rows['centered'] for rows in protected]}
    else:
        # 字格与空格已存、只缺圈注：圈注按存下的同一份大列框检测
        result, boxes = dict(stored), stored['bands']
    # 圈注只按请求检测：其它调用方（测试、导出）不必多付这一步的时间。
    if rings:
        result['rings'] = detect_rings(gray, boxes, load_ring_labels())
    if cache is not None:
        _store(cache, page, sha, algorithm, result)
    return result


def main():
    try:
        print(json.dumps(scan_grid(json.load(sys.stdin), MANIFEST, cache=paths.SCAN_GRID_CACHE_DIR),
                         ensure_ascii=False))
        return 0
    except Exception as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    sys.exit(main())
