#!/usr/bin/env python3
"""Frozen-scope, read-only comparison of frame providers and all downstream detections.

Run on the 867 nonblank first-proofread pages, retaining per-page outputs/errors.
This measures agreement, not accuracy; transcription and geometric labels do not
participate in predictions. A saved pre-refactor rule baseline can also be checked.
"""
from __future__ import annotations
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import sys
import time

os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('OMP_NUM_THREADS', '1')
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/dataset'))
import body_frame
import scan_grid


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def write(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')


def cells(bands):
    return np.array([[x1+(x2-x1)*c/2, y1+(y2-y1)*r/24,
                      x1+(x2-x1)*(c+1)/2, y1+(y2-y1)*(r+1)/24]
                     for x1, y1, x2, y2 in bands for c in range(2) for r in range(24)])


def set_comparison(a, b):
    return {'rules_count': len(a), 'yolo_count': len(b), 'intersection': len(a & b),
            'union': len(a | b), 'only_rules': sorted(a-b), 'only_yolo': sorted(b-a),
            'exact': a == b, 'jaccard': len(a & b)/len(a | b) if a | b else 1.}


def compare(a, b):
    ca, cb = cells(a['bands']), cells(b['bands'])
    lower, upper = np.maximum(ca[:, :2], cb[:, :2]), np.minimum(ca[:, 2:], cb[:, 2:])
    inter = np.maximum(upper-lower, 0).prod(1)
    union = (ca[:, 2:]-ca[:, :2]).prod(1)+(cb[:, 2:]-cb[:, :2]).prod(1)-inter
    # Corresponding corners of axis-aligned cell rectangles.
    delta = ca-cb
    corners = np.stack([np.hypot(delta[:, x], delta[:, y]) for x, y in [(0, 1), (2, 1), (2, 3), (0, 3)]], 1)
    worst = corners.max(1)
    out = {'grid': {'cells': len(ca), 'corner_max_per_cell_px': worst.tolist(),
                    'cell_iou': (inter/union).tolist(),
                    'band_coordinate_delta_px': np.abs(np.array(a['bands'])-b['bands']).tolist()}}
    blanks = lambda result: {f"{c['band']}:{c['col']}:{c['row']}" for c in result['blank_cells']}
    out['blanks'] = set_comparison(blanks(a), blanks(b))
    for key in ('large_rows', 'centered_rows'):
        slots = lambda result: {f'{band}:{row}' for band, rows in enumerate(result[key]) for row in rows}
        out[key] = set_comparison(slots(a), slots(b))
    ar, br = a.get('rings', []), b.get('rings', [])
    candidates = sorted((float(np.hypot(x['x']-y['x'], x['y']-y['y'])), i, j)
                        for i, x in enumerate(ar) for j, y in enumerate(br)
                        if np.hypot(x['x']-y['x'], x['y']-y['y']) <= 20 and abs(x['r']-y['r']) <= 8)
    used_a, used_b, matched = set(), set(), []
    for distance, i, j in candidates:
        if i in used_a or j in used_b:
            continue
        used_a.add(i); used_b.add(j)
        x, y = ar[i], br[j]
        matched.append({'rules_index': i, 'yolo_index': j, 'center_delta_px': distance,
                        'same_slot': x['band'] == y['band'] and round(x['row']) == round(y['row']),
                        'same_label': x.get('label') == y.get('label'),
                        'both_labels_known': x.get('label') is not None and y.get('label') is not None})
    out['rings'] = {'rules_count': len(ar), 'yolo_count': len(br), 'matched': matched,
                    'only_rules': [i for i in range(len(ar)) if i not in used_a],
                    'only_yolo': [j for j in range(len(br)) if j not in used_b],
                    'geometry_set_equal': len(ar) == len(br) == len(matched),
                    'slots_and_labels_equal': len(ar) == len(br) == len(matched) and all(x['same_slot'] and x['same_label'] for x in matched)}
    return out


def summarize(rows):
    paired = [r for r in rows if 'comparison' in r]
    result = {'pages': len(rows), 'paired_success': len(paired),
              'rules_failures': [r['page'] for r in rows if not r['rules_ok']],
              'yolo_failures': [r['page'] for r in rows if not r['yolo_ok']]}
    if not paired:
        return result
    grids = [r['comparison']['grid'] for r in paired]
    errors = np.concatenate([g['corner_max_per_cell_px'] for g in grids])
    ious = np.concatenate([g['cell_iou'] for g in grids])
    bands = np.array([g['band_coordinate_delta_px'] for g in grids])
    result['grid'] = {'cells': len(errors), 'mean_cell_max_corner_delta_px': float(errors.mean()),
                      'p95_cell_max_corner_delta_px': float(np.quantile(errors, .95)),
                      'max_cell_corner_delta_px': float(errors.max()), 'mean_cell_iou': float(ious.mean()),
                      'within4_cells': int((errors <= 4).sum()), 'within8_cells': int((errors <= 8).sum()),
                      'all_cells_within4_pages': sum(max(g['corner_max_per_cell_px']) <= 4 for g in grids),
                      'all_cells_within8_pages': sum(max(g['corner_max_per_cell_px']) <= 8 for g in grids),
                      'mean_band_coordinate_delta_px': float(bands.mean()), 'max_band_coordinate_delta_px': float(bands.max())}
    for key, per_page in [('blanks', 384), ('large_rows', 192), ('centered_rows', 192)]:
        values = [r['comparison'][key] for r in paired]
        totals = {k: sum(v[k] for v in values) for k in ('rules_count', 'yolo_count', 'intersection', 'union')}
        changed = sum(len(v['only_rules'])+len(v['only_yolo']) for v in values)
        result[key] = {**totals, 'exact_pages': sum(v['exact'] for v in values),
                       'changed_slots': changed, 'slot_agreement': 1-changed/(len(values)*per_page),
                       'micro_jaccard': totals['intersection']/totals['union'] if totals['union'] else 1.}
    rings = [r['comparison']['rings'] for r in paired]
    matches = [m for r in rings for m in r['matched']]
    known = [m for m in matches if m['both_labels_known']]
    result['rings'] = {'rules_count': sum(r['rules_count'] for r in rings),
                       'yolo_count': sum(r['yolo_count'] for r in rings), 'matched': len(matches),
                       'only_rules': sum(len(r['only_rules']) for r in rings),
                       'only_yolo': sum(len(r['only_yolo']) for r in rings),
                       'geometry_equal_pages': sum(r['geometry_set_equal'] for r in rings),
                       'slots_labels_equal_pages': sum(r['slots_and_labels_equal'] for r in rings),
                       'matched_same_slot': sum(m['same_slot'] for m in matches),
                       'matched_same_label_including_null': sum(m['same_label'] for m in matches),
                       'both_labels_known': len(known), 'known_same_label': sum(m['same_label'] for m in known)}
    return result


def downstream(job):
    row, image, prepared, spec, out, baseline = job
    results = {}
    for provider in ('rules', 'yolo'):
        start = time.perf_counter()
        try:
            if provider == 'yolo' and not prepared['ok']:
                raise body_frame.FrameUnavailable(prepared['error'])
            frame = body_frame.BodyFrame(**prepared['frame']) if provider == 'yolo' else None
            result = scan_grid.scan_grid({'page': row['page'], 'rings': True, 'frame': spec if provider == 'yolo' else 'rules'},
                                         image=image, frame_result=frame)
        except Exception as error:
            result = {'ok': False, 'error': str(error), 'error_type': type(error).__name__}
        result['wall_s'] = time.perf_counter()-start
        write(Path(out)/provider/f"{row['page']:04d}.json", result)
        results[provider] = result
    r, y = results['rules'], results['yolo']
    record = {'page': row['page'], 'split': row['split'], 'rules_ok': r['ok'], 'yolo_ok': y['ok'],
              'image_sha256': row['image_sha256']}
    if baseline:
        old = json.loads((Path(baseline)/f"{row['page']:04d}.json").read_text())
        clean = lambda d: {k: v for k, v in d.items() if k not in ('frame', 'wall_s')}
        record['legacy_exact_match'] = clean(old) == clean(r)
    if r['ok'] and y['ok']:
        record['comparison'] = compare(r, y)
    else:
        record['errors'] = {k: v.get('error') for k, v in results.items() if not v['ok']}
    write(Path(out)/'pages'/f"{row['page']:04d}.json", record)
    return record


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--annotations', type=Path, required=True)
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--baseline', type=Path)
    p.add_argument('--device', default='cpu')
    p.add_argument('--workers', type=int, default=4)
    p.add_argument('--pages', help='Explicit diagnostic subset only')
    a = p.parse_args()
    if a.out.exists():
        raise ValueError('Use a new output directory to preserve comparison evidence')
    data = json.loads(a.annotations.read_text())
    rows = data['pages']
    if len(rows) != 867 or data['counts']['source'] != 982 or len(data['excluded']) != 115:
        raise ValueError('Expected the frozen 982-page scope, excluding 115 blank/cover pages')
    if any(r['status'] != 'first' or r['page_type'] in ('blank', 'cover', 'blank_or_cover') for r in rows):
        raise ValueError('Only approved nonblank first-proofread pages may enter comparison')
    if a.pages:
        wanted = {int(s) for s in a.pages.split(',')}
        if wanted-{r['page'] for r in rows}:
            raise ValueError('Diagnostic subset outside scope')
        rows = [r for r in rows if r['page'] in wanted]
    spec = body_frame.normalize_spec({'type': 'yolo', 'device': a.device})
    identity = body_frame.fingerprint(spec)
    provenance = {'scope_counts': data['counts'], 'compared_pages': len(rows), 'annotation_sha256': sha(a.annotations),
                  'pipeline_sha256': scan_grid.algorithm_digest(), 'frame_fingerprint': identity, 'frame_spec': spec,
                  'weights_sha256': sha(body_frame.weight_path()), 'script_sha256': sha(__file__),
                  'note': 'Agreement only; rules are not gold. Labels and transcription are never used in inference.',
                  'ring_matching': 'One-to-one greedy ascending centre distance <=20px, radius difference <=8px; band ignored for physical matching; then compare band/rounded row and raw template label.'}
    write(a.out/'provenance.json', provenance)
    start = time.time(); jobs = []
    # Infer serially in one persistent GPU/MPS process, then fan out the CPU stages.
    # Coordinates are measured here, never copied from training annotations.
    for i, row in enumerate(rows, 1):
        image = (a.data/'images'/row['split']/row['image']).resolve()
        if sha(image) != row['image_sha256']:
            raise ValueError(f"Image changed: {row['page']}")
        with Image.open(image) as im:
            gray = np.asarray(im.convert('L'))
        try:
            frame = body_frame.detect_frame(body_frame.FrameContext(gray, image), spec)
            prepared = {'ok': True, 'frame': {k: v for k, v in frame.public().items() if k != 'point_order'}}
        except body_frame.FrameUnavailable as error:
            prepared = {'ok': False, 'error': str(error)}
        write(a.out/'frames'/f"{row['page']:04d}.json", prepared)
        jobs.append((row, str(image), prepared, spec, str(a.out), str(a.baseline) if a.baseline else None))
        if i % 100 == 0:
            print(json.dumps({'stage': 'frames', 'done': i, 'total': len(rows)}), flush=True)
    # Spawn prevents sharing an initialized CUDA runtime with CPU workers.
    import multiprocessing
    results = []
    with ProcessPoolExecutor(max_workers=a.workers, mp_context=multiprocessing.get_context('spawn')) as pool:
        futures = [pool.submit(downstream, job) for job in jobs]
        for i, f in enumerate(as_completed(futures), 1):
            results.append(f.result())
            if i % 25 == 0:
                print(json.dumps({'stage': 'downstream', 'done': i, 'total': len(rows), 'elapsed_s': round(time.time()-start, 1)}), flush=True)
    results.sort(key=lambda r: r['page'])
    if body_frame.fingerprint(spec) != identity or scan_grid.algorithm_digest() != provenance['pipeline_sha256']:
        raise ValueError('Code/model changed during comparison; results cannot be combined')
    report = {**provenance, 'elapsed_s': time.time()-start,
              'legacy_exact_pages': sum(r.get('legacy_exact_match', False) for r in results) if a.baseline else None,
              'legacy_mismatched_pages': [r['page'] for r in results if r.get('legacy_exact_match') is False],
              'summaries': {'all': summarize(results), **{s: summarize([r for r in results if r['split'] == s]) for s in ('train', 'val', 'test')}},
              'page_index': [{k: v for k, v in r.items() if k != 'comparison'} for r in results]}
    write(a.out/'summary.json', report)
    print(json.dumps(report['summaries']['all'], ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
