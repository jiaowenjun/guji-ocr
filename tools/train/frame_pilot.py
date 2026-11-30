#!/usr/bin/env python3
"""Build, train, evaluate the small coarse-frame/spine-exclusion pilot.

Use the existing var/venvs/yolo-ocr Python. Images are resolved from the manifest;
versioned annotations are never replaced by predictions. No OCR is performed.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import time

ROOT = Path(__file__).resolve().parents[2]
ANNOTATIONS = ROOT / 'datasets/kangxi-gold/frame-pilot-v1/annotations.json'
DATA = ROOT / 'var/datasets/kangxi-frame-pilot-v1'
RUNS = ROOT / 'var/models/frame-pilot/runs'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def records():
    return json.loads(ANNOTATIONS.read_text())['pages']


def source_root():
    path = ROOT / 'datasets/kangxi-gold/manifest.json'
    manifest = json.loads(path.read_text())
    return (path.parent / manifest['images_dir']).resolve()


def validate(rows):
    import numpy as np
    groups, hashes, pages = {}, {}, set()
    for row in rows:
        assert row['page'] not in pages, 'duplicate page'
        pages.add(row['page'])
        assert row['review_status'] == 'agent_visual_reviewed'
        for seen, key in [(groups, row['source_group']), (hashes, row['image_sha256'])]:
            assert key not in seen or seen[key] == row['split'], 'split leakage'
            seen[key] = row['split']
        q = row['body_quad']
        if q is None:
            assert row['target_status'] == 'not_applicable'
            continue
        q = np.asarray(q, dtype=float)
        assert q.shape == (4, 2) and np.isfinite(q).all()
        assert (q >= 0).all() and (q < [row['width'], row['height']]).all()
        edges = np.roll(q, -1, axis=0) - q
        nxt = np.roll(edges, -1, axis=0)
        assert (edges[:, 0] * nxt[:, 1] - edges[:, 1] * nxt[:, 0] > 0).all(), 'non-convex or misordered'
        assert q[:2, 1].max() < q[2:, 1].min() and q[[0, 3], 0].max() < q[[1, 2], 0].min()


def build():
    import numpy as np
    from PIL import Image, ImageDraw
    rows = records()
    validate(rows)
    src = source_root()
    DATA.mkdir(parents=True, exist_ok=True)
    review = DATA / 'review'
    review.mkdir(exist_ok=True)
    cards = []
    for row in rows:
        p = row['page']; split = row['split']
        source = src / row['image']
        assert sha(source) == row['image_sha256'], f'image changed: {p}'
        for part in ['images', 'labels']:
            (DATA / part / split).mkdir(parents=True, exist_ok=True)
        dest = DATA / 'images' / split / f'{p:04d}.jpg'
        shutil.copy2(source, dest)
        label = ''
        if row['body_quad']:
            q = np.asarray(row['body_quad'], dtype=float) / [row['width'], row['height']]
            lo, hi = q.min(0), q.max(0)
            # YOLO visibility=1 trains known inferred coordinates; 2 means visible.
            values = [0, *((lo + hi) / 2).tolist(), *(hi - lo).tolist()]
            for point, status in zip(q, row['point_status']):
                values.extend([*point.tolist(), 2 if status == 'visible' else 1])
            label = ' '.join(f'{v:.8f}' for v in values) + '\n'
        (DATA / 'labels' / split / f'{p:04d}.txt').write_text(label)
        im = Image.open(source).convert('RGB')
        if row['body_quad']:
            d = ImageDraw.Draw(im)
            points = [tuple(x) for x in row['body_quad']]
            d.line(points + [points[0]], fill='#00aaff', width=4)
            for i, (x, y) in enumerate(points):
                d.ellipse((x-5, y-5, x+5, y+5), fill='#ee3344')
                d.text((x+9, y+4), ['TL', 'TR', 'BR', 'BL'][i], fill='red')
        im.save(review / f'{p:04d}.jpg', quality=92)
        cards.append(f'<article><h2>@{p} · {split} · {row["spine_side"]}</h2><img src="{p:04d}.jpg"><pre>{json.dumps(row["body_quad"])}</pre></article>')
    yaml_data = {'path': str(DATA), 'train': 'images/train', 'val': 'images/val', 'test': 'images/test',
                 'names': {0: 'body_frame'}, 'kpt_shape': [4, 3], 'flip_idx': [1, 0, 3, 2],
                 'kpt_names': {0: ['TL', 'TR', 'BR', 'BL']}, 'kpt_oks_sigmas': [0.25]*4}
    # JSON is a YAML subset and avoids an unnecessary PyYAML dependency.
    (DATA / 'data.yaml').write_text(json.dumps(yaml_data, indent=2)+'\n')
    (review / 'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Frame pilot labels</title><style>body{background:#eee;font:16px system-ui;margin:24px}main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}article{background:white;padding:16px}img{width:100%}pre{white-space:pre-wrap}</style><h1>粗框内缘与鱼尾栏排除 · 37 页试验标注</h1><p>蓝线为目标四边形。已由 Codex 逐页两轮视觉复核；尚未经独立人工复核，不是正式人工金标。</p><main>'+''.join(cards)+'</main>')
    report = {'annotations_sha256': sha(ANNOTATIONS), 'counts': {s:sum(r['split']==s for r in rows) for s in ['train','val','test']},
              'source': str(src), 'image_hashes_checked': len(rows), 'split_leakage': False,
              'label_quality': 'agent_visual_reviewed; independent human review pending'}
    (DATA / 'build.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))


def train(args):
    import platform
    import torch
    import ultralytics
    from ultralytics import YOLO
    torch.set_num_threads(4)
    if args.device == 'mps':
        assert torch.backends.mps.is_available()
    validate(records())
    build_info = json.loads((DATA/'build.json').read_text())
    if build_info['annotations_sha256'] != sha(ANNOTATIONS):
        raise ValueError('Exported dataset is stale; run build before training.')
    weights = args.weights.resolve()
    if (RUNS / args.name).exists():
        raise ValueError('Choose a new run name; existing experiments are preserved.')
    data_config = json.loads((DATA/'data.yaml').read_text())
    data_config['kpt_oks_sigmas'] = [args.oks_sigma]*4
    config_path = DATA/'configs'/f'{args.name}.yaml'
    config_path.parent.mkdir(exist_ok=True)
    config_path.write_text(json.dumps(data_config, indent=2)+'\n')
    annotation_hash = sha(ANNOTATIONS)
    model = YOLO(str(weights))
    cfg = dict(data=str(config_path), device=args.device, imgsz=args.imgsz, batch=1,
               nbs=args.nbs, epochs=args.epochs, patience=args.epochs, workers=0, cache=False,
               amp=False, seed=20261127, deterministic=True, optimizer='AdamW',
               lr0=args.lr0, lrf=0.1, weight_decay=0.0005, warmup_epochs=2,
               freeze=args.freeze, mosaic=0, mixup=0, copy_paste=0, cutmix=0,
               degrees=1.5, translate=0.025, scale=0.06, shear=0, perspective=0,
               fliplr=0, flipud=0, hsv_h=0, hsv_s=0.1, hsv_v=0.12,
               plots=False, save=True, save_period=5, project=str(RUNS), name=args.name,
               exist_ok=False, val=True, verbose=False)
    journal = ROOT / 'logs/frame-pilot' / (args.name+'.epochs.jsonl')
    journal.parent.mkdir(parents=True, exist_ok=True)
    started=time.time()
    def epoch_end(t):
        # Ultralytics also invokes this callback after final best-checkpoint validation.
        if t.epoch >= args.epochs:
            return
        payload={'epoch':t.epoch+1,'elapsed_s':round(time.time()-started,2),
                 'metrics':{k:float(v) for k,v in t.metrics.items()},
                 'mps_allocated_bytes':torch.mps.current_allocated_memory() if args.device=='mps' else None}
        with journal.open('a') as f:f.write(json.dumps(payload)+'\n')
        print('PILOT_EPOCH '+json.dumps(payload),flush=True)
    model.add_callback('on_fit_epoch_end',epoch_end)
    model.train(**cfg)
    out=Path(model.trainer.save_dir)
    assert sha(ANNOTATIONS) == annotation_hash, 'Annotations changed during training.'
    shutil.copy2(config_path, out/'data-config.json')
    provenance={'annotations_sha256':annotation_hash,'pretrained_sha256':sha(weights),
                'initial_weights':str(weights),
                'data_config_sha256':sha(config_path),'oks_sigma':args.oks_sigma,
                'python':platform.python_version(),'torch':torch.__version__,'ultralytics':ultralytics.__version__,
                'device':args.device,'elapsed_s':time.time()-started,'config':cfg,
                'last':str(out/'weights/last.pt'),'best_by_ultralytics_fitness':str(out/'weights/best.pt')}
    (out/'provenance.json').write_text(json.dumps(provenance,indent=2)+'\n')
    print('TRAIN_COMPLETE '+str(out),flush=True)


def predict(args):
    import numpy as np
    import torch
    from PIL import Image, ImageDraw
    from ultralytics import YOLO
    torch.set_num_threads(4)
    model = YOLO(str(args.weights))
    started = time.perf_counter()
    result = model.predict(str(args.image), device=args.device, imgsz=args.imgsz,
                           conf=.1, max_det=5, verbose=False, nms=False if args.end2end else None)[0]
    quad = None
    confidence = None
    valid = False
    if len(result.boxes):
        i = int(result.boxes.conf.argmax())
        q = result.keypoints.xy[i].cpu().numpy()
        confidence = float(result.boxes.conf[i])
        quad = q.tolist()
        edges = np.roll(q, -1, axis=0) - q
        nxt = np.roll(edges, -1, axis=0)
        h, w = result.orig_shape
        valid = bool(q.shape == (4, 2) and np.isfinite(q).all() and
                     (q >= 0).all() and (q < [w, h]).all() and
                     (edges[:, 0]*nxt[:, 1] - edges[:, 1]*nxt[:, 0] > 0).all())
    payload = {'image': str(args.image.resolve()), 'image_sha256': sha(args.image),
               'checkpoint': str(args.weights.resolve()), 'checkpoint_sha256': sha(args.weights),
               'boundary_policy': 'coarse_inner_minus_spine_v1',
               'point_order': ['TL', 'TR', 'BR', 'BL'], 'body_quad': quad,
               'image_size': list(reversed(result.orig_shape)), 'confidence': confidence,
               'valid_geometry': valid, 'needs_review': True,
               'note': 'Experimental frame model; detection confidence is not geometric accuracy.',
               'imgsz': args.imgsz, 'device': args.device, 'nms': False if args.end2end else None,
               'wall_s_including_first_inference': time.perf_counter()-started}
    args.out.mkdir(parents=True, exist_ok=True)
    stem = args.image.stem
    (args.out/f'{stem}.json').write_text(json.dumps(payload, indent=2)+'\n')
    with Image.open(args.image) as source:
        im = source.convert('RGB')
    if quad:
        points = [tuple(p) for p in quad]
        ImageDraw.Draw(im).line(points+[points[0]], fill='#f32437', width=4)
    im.save(args.out/f'{stem}.jpg', quality=92)
    print(json.dumps(payload, indent=2))


def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('build')
    t=sub.add_parser('train');t.add_argument('--name',default='mps640-v2');t.add_argument('--epochs',type=int,default=60)
    t.add_argument('--imgsz',type=int,default=640);t.add_argument('--freeze',type=int,default=10);t.add_argument('--device',default='mps')
    t.add_argument('--nbs',type=int,default=4);t.add_argument('--oks-sigma',type=float,default=.25)
    t.add_argument('--weights',type=Path,default=ROOT/'var/models/frame-pilot/yolo26n-pose.pt')
    t.add_argument('--lr0',type=float,default=.001)
    inference=sub.add_parser('predict')
    inference.add_argument('--image',type=Path,required=True);inference.add_argument('--weights',type=Path,required=True)
    inference.add_argument('--out',type=Path,default=ROOT/'var/frame-pilot/predictions')
    inference.add_argument('--imgsz',type=int,default=640);inference.add_argument('--device',default='mps')
    inference.add_argument('--end2end',action='store_true',help='Use YOLO26 one-to-one inference (nms=False).')
    args=p.parse_args()
    if args.command=='build':build()
    elif args.command=='train':train(args)
    else:predict(args)


if __name__=='__main__':
    main()
