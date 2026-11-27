#!/usr/bin/env python3
"""Measure local single-page frame inference, retaining coordinates for parity checks."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import time

import numpy as np


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--weights', type=Path, required=True)
    p.add_argument('--annotations', type=Path, required=True)
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--devices', default='cpu,mps')
    p.add_argument('--pages', default='480,481,630,638,840,841,857,859,1240,1241')
    p.add_argument('--imgsz', type=int, default=960)
    a = p.parse_args()
    import torch
    import ultralytics
    from ultralytics import YOLO
    torch.set_num_threads(4)
    by_id = {r['page']: r for r in json.loads(a.annotations.read_text())['pages']}
    rows = [by_id[int(n)] for n in a.pages.split(',')]
    results = {}
    for device in a.devices.split(','):
        model = YOLO(str(a.weights))
        samples, predictions = [], []
        # One complete warmup round includes the different scan aspect ratios.
        for iteration in range(4):
            for row in rows:
                start = time.perf_counter()
                r = model.predict(str(a.data/'images'/row['split']/row['image']),
                                  device=device, imgsz=a.imgsz, conf=.1, max_det=5,
                                  nms=False, verbose=False)[0]
                quad, conf = None, None
                if len(r.boxes):
                    i = int(r.boxes.conf.argmax())
                    quad = r.keypoints.xy[i].cpu().numpy().tolist()
                    conf = float(r.boxes.conf[i])
                if device == 'mps':
                    torch.mps.synchronize()
                elapsed = (time.perf_counter()-start)*1000
                if iteration > 0:
                    samples.append({'page': row['page'], 'iteration': iteration, 'wall_ms': elapsed})
                if iteration == 1:
                    predictions.append({'page': row['page'], 'quad': quad, 'confidence': conf})
        times = [s['wall_ms'] for s in samples]
        results[device] = {'samples': samples, 'predictions': predictions,
                           'median_ms': float(np.median(times)), 'p95_ms': float(np.quantile(times, .95)),
                           'mean_ms': float(np.mean(times))}
        del model
        if device == 'mps':
            torch.mps.empty_cache()
    report = {'weights_sha256': hashlib.sha256(a.weights.read_bytes()).hexdigest(),
              'annotations_sha256': hashlib.sha256(a.annotations.read_bytes()).hexdigest(),
              'python': platform.python_version(), 'platform': platform.platform(),
              'torch': torch.__version__, 'ultralytics': ultralytics.__version__,
              'imgsz': a.imgsz, 'nms': False, 'torch_threads': 4,
              'note': 'Loaded-model single-image wall time includes image decode, preprocessing, inference and coordinate retrieval; one full warmup round excluded; three measured rounds.',
              'devices': results}
    if 'cpu' in results and 'mps' in results:
        differences = []
        for cpu, mps in zip(results['cpu']['predictions'], results['mps']['predictions']):
            if cpu['quad'] is not None and mps['quad'] is not None:
                delta = np.linalg.norm(np.array(cpu['quad'])-np.array(mps['quad']), axis=1)
                differences.append({'page': cpu['page'], 'max_corner_delta_px': float(delta.max())})
        report['cpu_mps_coordinate_difference'] = differences
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({d: {k: v for k, v in r.items() if k.endswith('_ms')} for d, r in results.items()}, indent=2))


if __name__ == '__main__':
    main()
