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
import body_frame
from ocr_scan import detect_blank_cells, detect_grid, detect_rings, fit_vertical, load_ring_labels, protected_rows, segmentation

MANIFEST = paths.GOLD_DIR / 'manifest.json'


def band_boxes(gray, width, height, *, frame=None, image_path=None, frame_out=None, prepared=None):
    """The eight fitted band boxes of a scan, rightmost first; each to its own top edge and row pitch."""
    dark = (gray < segmentation.DARK_THR).astype(float)
    located = prepared or body_frame.detect_frame(body_frame.FrameContext(gray, image_path, detect_grid), frame)
    detected = body_frame.grid_from_frame(dark, located)
    if frame_out is not None:
        frame_out.update(located.public(), requested=body_frame.normalize_spec(frame))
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
           Path(ocr_scan.segmentation.__file__).resolve(), ocr_scan.RING_LABEL_FILE,
           Path(body_frame.__file__).resolve())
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


def resolve_image(request, manifest_path=MANIFEST, image=None):
    if not isinstance(request, dict):
        raise ValueError('原图识别请求必须为对象')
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
    return page, image_path


def scan_frame(request, manifest_path=MANIFEST, image=None):
    """Read-only frame endpoint; does not run cells, blanks, rings, or OCR."""
    _, image_path = resolve_image(request, manifest_path, image)
    with Image.open(image_path) as im:
        gray = np.asarray(im.convert('L'))
    spec = body_frame.normalize_spec(request.get('frame'))
    result = body_frame.detect_frame(body_frame.FrameContext(gray, image_path), spec)
    return {'ok': True, 'width': gray.shape[1], 'height': gray.shape[0],
            'frame': {**result.public(), 'requested': spec}}


def scan_grid(request, manifest_path=MANIFEST, cache=None, image=None, *, frame_result=None):
    """``image`` is a trusted local override for prewarming/batch evaluation.
    ``frame_result`` reuses a measured frame in batch runs, never HTTP or cached.
    """
    if isinstance(request, dict) and request.get('source', 'site') != 'site':
        return original_scan_grid(request, manifest_path, cache, image, frame_result=frame_result)
    page, image_path = resolve_image(request, manifest_path, image)
    spec = body_frame.normalize_spec(request.get('frame'))
    explicit_frame = 'frame' in request or frame_result is not None
    if frame_result is not None and cache is not None:
        raise ValueError('Prepared experimental frames cannot use the production cache')
    rings = bool(request.get('rings'))
    stored = None
    if cache is not None:
        sha, algorithm = _file_digest(image_path), algorithm_digest()
        if explicit_frame:
            strategy = body_frame.fingerprint(spec)
            cache = Path(cache)/'frames'/strategy
            algorithm = hashlib.sha256((algorithm+strategy).encode()).hexdigest()
        stored = None if request.get('refresh') else _stored(cache, page, sha, algorithm)
        if stored is not None and (not rings or 'rings' in stored):
            return {key: value for key, value in stored.items() if rings or key != 'rings'}
    with Image.open(image_path) as image:
        width, height = image.size
        gray = np.asarray(image.convert('L'))
    if stored is None:
        metadata = {}
        boxes = band_boxes(gray, width, height, frame=spec, image_path=image_path,
                           frame_out=metadata, prepared=frame_result)
        protected = protected_rows(gray, boxes)
        result = {'ok': True, 'width': width, 'height': height, 'bands': boxes,
                  'blank_cells': detect_blank_cells(gray, boxes, protected),
                  # 字头/居中标签所在行：阅读序对齐的锚点，只来自原图墨迹。
                  'large_rows': [rows['large'] for rows in protected],
                  'centered_rows': [rows['centered'] for rows in protected]}
        if explicit_frame:
            result['frame'] = metadata
    else:
        # 字格与空格已存、只缺圈注：圈注按存下的同一份大列框检测
        result, boxes = dict(stored), stored['bands']
    # 圈注只按请求检测：其它调用方（测试、导出）不必多付这一步的时间。
    if rings:
        result['rings'] = detect_rings(gray, boxes, load_ring_labels())
    # A transient model failure must not pin the fallback result in cache.
    if cache is not None and not result.get('frame', {}).get('diagnostics', {}).get('fallback_used'):
        _store(cache, page, sha, algorithm, result)
    return result


def original_scan_grid(request, manifest_path=MANIFEST, cache=None, image=None, *, frame_result=None, allow_unlisted=False):
    """Original display and geometry share one resolver and an isolated cache."""
    import cv2
    import original_grid
    import original_frame
    import original_layout
    import scan_source

    if request.get('source') != 'original':
        raise ValueError('扫描图来源无效')
    if image is not None or frame_result is not None:
        raise ValueError('原始图请求不接受覆盖路径或实验版框')
    if body_frame.normalize_spec(request.get('frame')) != {'type': 'rules'}:
        raise ValueError('原始扫描图使用原图规则定位；站点模型仅用于站点图复核')
    page = request.get('page')
    image_path, source = scan_source.resolve_source(page, manifest_path, 'original', allow_unlisted=allow_unlisted)
    rings = bool(request.get('rings'))
    if cache is not None:
        cache = Path(cache) / 'original'
        dependencies = [original_grid, original_frame, original_layout, scan_source]
        algorithm = hashlib.sha256((algorithm_digest() + cv2.__version__ +
            ''.join(_file_digest(Path(module.__file__)) for module in dependencies)).encode()).hexdigest()
        sha = _file_digest(image_path)
        stored = None if request.get('refresh') else _stored(cache, page, sha, algorithm)
        if stored is not None and stored.get('source') == source and (not rings or 'rings' in stored):
            return {k: v for k, v in stored.items() if rings or k != 'rings'}
    if source['kind'] == 'site':
        result = scan_grid({'page': page, 'rings': rings}, manifest_path, image=image_path)
    else:
        with Image.open(image_path) as im:
            result = original_grid.scan_original(im, rings=rings)
    result['source'] = source
    if cache is not None:
        _store(cache, page, sha, algorithm, result)
    return result


def main():
    try:
        request = json.load(sys.stdin)
        result = scan_frame(request) if '--frame-only' in sys.argv else scan_grid(request, MANIFEST, cache=paths.SCAN_GRID_CACHE_DIR)
        print(json.dumps(result,
                         ensure_ascii=False))
        return 0
    except Exception as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    sys.exit(main())
