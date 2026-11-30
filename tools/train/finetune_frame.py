#!/usr/bin/env python3
"""Bounded fine-tuning with frozen validation geometry and no test-driven choice.

This starts a NEW AdamW optimizer/schedule from accepted weights, not a resume.
Geometry callbacks run on rank zero after checkpoint saving; Ultralytics then
broadcasts the stop flag to both workers. The original model is always eligible.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/eval'))
from eval_frame_pilot import convex, geometry, summarize
from train_frame import install_worker_loss, frame_keypoint_forward


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n')
    os.replace(tmp, path)


def data_identity(data_dir, original):
    """Verify every training/validation image and exact exported label bytes."""
    records = []
    for row in original['pages']:
        if row['split'] not in ('train', 'val'):
            continue
        im = data_dir/'images'/row['split']/row['image']
        label = data_dir/'labels'/row['split']/f"{row['page']:04d}.txt"
        if sha(im) != row['image_sha256']:
            raise ValueError(f"Image changed: {row['page']}")
        q = np.asarray(row['body_quad'])/[row['width'], row['height']]
        lo, hi = q.min(0), q.max(0)
        values = [0, *((lo+hi)/2), *(hi-lo)]
        for point, visibility in zip(q, row['point_status']):
            values.extend([*point, 2 if visibility=='visible' else 1])
        if label.read_text() != ' '.join(f'{x:.8f}' for x in values)+'\n':
            raise ValueError(f"Training/validation labels differ from frozen export: {row['page']}")
        records.append({'page': row['page'], 'split': row['split'], 'image_sha256': sha(im), 'label_sha256': sha(label)})
    for split in ('train', 'val'):
        expected = {r['image'] for r in original['pages'] if r['split'] == split}
        if {p.name for p in (data_dir/'images'/split).iterdir() if p.is_file()} != expected:
            raise ValueError('Extra/missing images in exported split')
        expected_labels = {Path(p).stem+'.txt' for p in expected}
        if {p.name for p in (data_dir/'labels'/split).glob('*.txt')} != expected_labels:
            raise ValueError('Extra/missing labels in exported split')
    digest = hashlib.sha256(json.dumps(records, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return {'sha256': digest, 'counts': {s: sum(r['split']==s for r in records) for s in ('train', 'val')}, 'files': records}


def validate_validation(rows):
    if not rows or any(r['split'] != 'val' or r['training_allowed'] is not False for r in rows):
        raise ValueError('Only held-out validation pages may influence training')
    if len({r['page'] for r in rows}) != len(rows):
        raise ValueError('Duplicate validation pages')
    for tier in ('core', 'challenge'):
        if not any(r['tier'] == tier and r['body_quad'] is not None for r in rows):
            raise ValueError('Both quality tiers required')


def confirmed_validation_row(row, record, record_hash, source_hash):
    """Promote confirmed pending pages into challenge, retaining their history."""
    for key in ('page', 'image', 'image_sha256', 'split', 'source_group'):
        if record.get(key) != row.get(key):
            raise ValueError(f'Human validation {key} mismatch on page {row["page"]}')
    if (row['split'] != 'val' or record.get('source_annotations_sha256') != source_hash or
            record.get('status') != 'confirmed' or record.get('corner_confirmed') != [True]*4 or
            record.get('training_allowed') is not False or
            record.get('boundary_policy') != row['boundary_policy'] or
            record.get('spine_side') not in ('left', 'right')):
        raise ValueError(f'Unconfirmed or stale human validation page {row["page"]}')
    q = np.asarray(record.get('body_quad'), dtype=float)
    if not convex(q) or (q < 0).any() or (q >= [row['width'], row['height']]).any():
        raise ValueError(f'Invalid human validation geometry on page {row["page"]}')
    return dict(row, body_quad=record['body_quad'], spine_side=record['spine_side'],
                tier='challenge' if row['tier'] == 'pending' else row['tier'],
                prior_review_tier=row['tier'], human_record_sha256=record_hash, human_reviewed=True)


def score_validation(rows, predictions):
    validate_validation(rows)
    lookup = {r['page']: r for r in predictions}
    if len(lookup) != len(predictions):
        raise ValueError('Duplicate predictions')
    scored, pending = [], []
    for row in rows:
        q = lookup.get(row['page'], {}).get('pred_quad')
        if row['tier'] == 'pending':
            pending.append(row['page'])
            continue
        scored.append({'page': row['page'], 'tier': row['tier'], 'split': 'val', 'spine_side': row['spine_side'],
                       'gt_body': True, 'pred_quad': q, 'image_diagonal': float(np.hypot(row['width'], row['height'])),
                       'geometry': geometry(q, row)})
    return {'summaries': {tier: summarize([r for r in scored if r['tier']==tier]) for tier in ('core', 'challenge')},
            'pages': scored, 'pending_pages': pending}


def eligible(report, baseline, margin):
    """Challenge regression guard; this is a selection gate, not release approval."""
    for tier in ('core', 'challenge'):
        current, old = report['summaries'][tier], baseline['summaries'][tier]
        if current['miss_or_invalid'] > old['miss_or_invalid'] or current['pass8_pages'] < old['pass8_pages']:
            return False
    return report['summaries']['challenge']['selection_score_px'] <= baseline['summaries']['challenge']['selection_score_px']+margin


def advance(state, report, epoch, protocol):
    state = dict(state)
    value = report['summaries']['core']['selection_score_px']
    ok = eligible(report, state['baseline'], protocol['challenge_margin_px'])
    new_best = ok and value < state['best_score_px']
    if new_best:
        state.update(best_score_px=value, best_epoch=epoch)
    # Accumulate small gains against the last substantial improvement, rather
    # than resetting patience for each tiny numerical fluctuation.
    if ok and state['anchor_score_px']-value >= protocol['min_delta_px']:
        state.update(anchor_score_px=value, last_improvement_epoch=epoch)
    state.update(last_epoch=epoch, stop=epoch-state['last_improvement_epoch'] >= protocol['patience_epochs'])
    return state, new_best, ok


def predict(weights, rows, data, device, imgsz):
    import torch
    from ultralytics import YOLO
    model = YOLO(str(weights))
    predictions = []
    for row in rows:
        result = model.predict(str(data/'images'/row['split']/row['image']), imgsz=imgsz, device=device,
                               conf=.1, max_det=5, nms=False, rect=True, verbose=False)[0]
        q = None
        if len(result.boxes) and result.keypoints is not None:
            q = result.keypoints.xy[int(result.boxes.conf.argmax())].cpu().numpy().tolist()
        predictions.append({'page': row['page'], 'split': row['split'], 'image_sha256': row['image_sha256'], 'pred_quad': q})
    del model
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    return predictions


class GeometryMonitor:
    def __init__(self, work, data, protocol, rows, baseline, weights):
        self.work, self.data = Path(work), Path(data)
        self.protocol, self.rows, self.baseline = protocol, rows, baseline
        value = baseline['summaries']['core']['selection_score_px']
        self.state = {'baseline': baseline, 'best_score_px': value, 'anchor_score_px': value,
                      'best_epoch': 0, 'last_improvement_epoch': 0, 'last_epoch': 0, 'stop': False}
        self.selected = {'epoch': 0, 'checkpoint': str(weights), 'sha256': sha(weights), 'core_score_px': value}
        self.started = time.time()

    def saved(self, trainer):
        if int(os.environ.get('RANK', '-1')) not in (-1, 0):
            return
        epoch = trainer.epoch+1
        record = {'epoch': epoch, 'elapsed_s': round(time.time()-self.started, 2),
                  'train_losses': {k: float(v) for k,v in trainer.label_loss_items(trainer.tloss, prefix='train').items()},
                  'metrics': {k: float(v) for k,v in trainer.metrics.items()}, 'lr': trainer.lr}
        with (self.work/'epochs.jsonl').open('a') as f:
            f.write(json.dumps(record)+'\n')
        print('FRAME_FINETUNE_EPOCH '+json.dumps(record), flush=True)
        if epoch % self.protocol['eval_every'] and epoch != self.protocol['max_epochs'] and not trainer.stop:
            return
        weights = Path(trainer.last)
        report = score_validation(self.rows, predict(weights, self.rows, self.data, str(trainer.device), self.protocol['imgsz']))
        report.update(epoch=epoch, weights_sha256=sha(weights), validation_sha256=self.protocol['validation_sha256'])
        self.state, new_best, ok = advance(self.state, report, epoch, self.protocol)
        report.update(eligible=ok, new_best=new_best, early_stop=self.state['stop'],
                      last_significant_improvement_epoch=self.state['last_improvement_epoch'])
        write(self.work/'geometry'/f'epoch-{epoch:03d}.json', report)
        if new_best:
            target = self.work/'geometry-selected.pt'
            shutil.copy2(weights, target)
            self.selected = {'epoch': epoch, 'checkpoint': str(target), 'sha256': sha(target),
                             'core_score_px': self.state['best_score_px']}
        write(self.work/'selection.json', {'selected': self.selected, 'state': {k:v for k,v in self.state.items() if k!='baseline'},
                                           'test_used_for_selection': False, 'protocol_sha256': sha(self.work/'protocol.json')})
        print('FRAME_GEOMETRY '+json.dumps({k:report[k] for k in ('epoch','summaries','eligible','new_best','early_stop')}), flush=True)
        trainer.stop |= self.state['stop']

    def finished(self, trainer):
        if int(os.environ.get('RANK', '-1')) in (-1, 0):
            write(self.work/'complete.json', {'status': 'complete', 'epochs_completed': trainer.epoch+1,
                                             'elapsed_s': time.time()-self.started, 'selected': self.selected,
                                             'early_stop': self.state['stop'], 'test_used_for_selection': False})


def prepare(args):
    from eval_frame_geometry import load_reviewed_dataset
    if args.work.exists():
        raise ValueError('Use a new experiment directory')
    original = json.loads(args.original.read_text())
    training_annotations_path = args.training_annotations or args.original
    training_annotations = json.loads(training_annotations_path.read_text())
    reviewed = load_reviewed_dataset(args.reviewed, args.original)
    rows = [r for r in reviewed['pages'] if r['split']=='val']
    human_record_hashes = None
    if args.human_pages_dir:
        human_dir = args.human_pages_dir
        human = {}
        for path in human_dir.glob('*.json'):
            record = json.loads(path.read_text())
            if path.stem != f"{record.get('page', -1):04d}":
                raise ValueError(f'Human validation filename mismatch: {path.name}')
            human[record['page']] = (record, sha(path))
        if len(human) != 72:
            raise ValueError('Expected all 72 confirmed geometry pages for human-gold validation.')
        if {r['page'] for r in rows} - human.keys():
            raise ValueError('Human review records do not cover all validation pages.')
        validated_rows = []
        human_record_hashes = {}
        for row in rows:
            record, record_hash = human[row['page']]
            row = confirmed_validation_row(row, record, record_hash, sha(args.reviewed))
            validated_rows.append(row)
            human_record_hashes[f'{record["page"]:04d}.json'] = record_hash
        rows = validated_rows
    validate_validation(rows)
    identity = data_identity(args.data, training_annotations)
    if identity['counts'] != {'train':795,'val':38}:
        raise ValueError('This controlled experiment uses the frozen 795/38 split')
    args.work.mkdir(parents=True)
    write(args.work/'validation.json', {'pages': rows, 'reviewed_annotations_sha256': sha(args.reviewed),
                                      'quality': ('Manually confirmed four-corner records; page records do not contain reviewer names.'
                                                  if human_record_hashes else reviewed['quality']),
                                      'human_validation_record_hashes': human_record_hashes})
    write(args.work/'data-identity.json', identity)
    protocol = {'schema_version':1, 'purpose':'bounded fine-tune, new optimizer; not resume or automatic release',
                'initial_weights_sha256':sha(args.weights), 'source_annotations_sha256':sha(args.original),
                'training_annotations_sha256':sha(training_annotations_path),
                'data_config_sha256':sha(args.data/'data.json'), 'data_identity_sha256':sha(args.work/'data-identity.json'),
                'validation_sha256':sha(args.work/'validation.json'), 'reviewed_annotations_sha256':sha(args.reviewed),
                'human_validation_record_hashes':human_record_hashes,
                'max_epochs':60, 'eval_every':5, 'patience_epochs':20, 'min_delta_px':.2, 'challenge_margin_px':.5,
                'lr0':.0001, 'warmup_bias_lr':0.0, 'imgsz':960, 'batch':24, 'nbs':24, 'loss':'smooth_l1', 'seed':20261127,
                'selection':'minimum core-val missing-penalized mean corner error; no missing/Pass@8 regression in either tier; challenge mean <= baseline+0.5px',
                'test_used_for_selection':False, 'source_files': {str(p.relative_to(ROOT)):sha(p) for p in
                    [Path(__file__),ROOT/'tools/train/train_frame.py',ROOT/'tools/train/run_frame_finetune_126.sh',
                     ROOT/'tools/train/run_frame_human30_126.sh',ROOT/'tools/eval/eval_frame_pilot.py']}}
    write(args.work/'protocol.json', protocol)
    print(json.dumps({k:protocol[k] for k in ('max_epochs','lr0','eval_every','patience_epochs','validation_sha256')}))


def train(args):
    import torch
    import ultralytics
    from ultralytics import YOLO
    from ultralytics.utils.loss import KeypointLoss
    torch.set_num_threads(4)
    KeypointLoss.forward = frame_keypoint_forward
    work, data = args.work.resolve(), args.data.resolve()
    if (work/'started.json').exists() or (work/'run').exists():
        raise ValueError('Experiment already started; never silently overwrite or restart')
    protocol = json.loads((work/'protocol.json').read_text())
    training_annotations_path = args.training_annotations or args.original
    checks = [(args.weights,protocol['initial_weights_sha256']), (args.original,protocol['source_annotations_sha256']),
              (training_annotations_path,protocol.get('training_annotations_sha256', protocol['source_annotations_sha256'])),
              (data/'data.json',protocol['data_config_sha256']), (work/'data-identity.json',protocol['data_identity_sha256']),
              (work/'validation.json',protocol['validation_sha256'])]
    if protocol.get('human_validation_record_hashes'):
        if args.human_pages_dir is None:
            raise ValueError('This experiment requires its frozen human validation records.')
        checks += [(args.human_pages_dir/name, digest)
                   for name, digest in protocol['human_validation_record_hashes'].items()]
    checks += [(ROOT/p,digest) for p,digest in protocol['source_files'].items()]
    if any(sha(p)!=digest for p,digest in checks):
        raise ValueError('Frozen experiment input changed')
    original = json.loads(args.original.read_text())
    training_annotations = json.loads(training_annotations_path.read_text())
    expected = json.loads((work/'data-identity.json').read_text())
    actual = data_identity(data, training_annotations)
    if actual != expected:
        raise ValueError('Training images or labels changed after the local snapshot')
    rows = json.loads((work/'validation.json').read_text())['pages']
    validate_validation(rows)
    write(work/'started.json', {'started_at_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
                               'torch':torch.__version__,'ultralytics':ultralytics.__version__,
                               'cuda':torch.version.cuda,'device':args.device,'protocol_sha256':sha(work/'protocol.json'),
                               'thread_environment':{k:os.environ.get(k) for k in ('MKL_THREADING_LAYER','OMP_NUM_THREADS','OPENBLAS_NUM_THREADS')}})
    first_device = args.device.split(',')[0]
    baseline = score_validation(rows, predict(args.weights, rows, data, first_device, protocol['imgsz']))
    write(work/'baseline.json', baseline)
    monitor = GeometryMonitor(work, data, protocol, rows, baseline, args.weights.resolve())
    write(work/'selection.json', {'selected':monitor.selected,'test_used_for_selection':False,'protocol_sha256':sha(work/'protocol.json')})
    cfg = json.loads((data/'data.json').read_text());cfg['path'] = str(data)
    cfg.pop('test', None)  # Training config contains no test split path.
    write(work/'data.yaml', cfg)
    model = YOLO(str(args.weights))
    model.add_callback('on_train_start', install_worker_loss)
    model.add_callback('on_model_save', monitor.saved)
    model.add_callback('on_train_end', monitor.finished)
    model.train(data=str(work/'data.yaml'), device=args.device, imgsz=protocol['imgsz'], batch=protocol['batch'],
                nbs=protocol['nbs'], epochs=protocol['max_epochs'], patience=protocol['max_epochs'],
                workers=2, cache=False, amp=False, seed=protocol['seed'], deterministic=True,
                optimizer='AdamW', lr0=protocol['lr0'], lrf=.1, weight_decay=.0005, warmup_epochs=2,
                warmup_bias_lr=protocol['warmup_bias_lr'],
                freeze=0, rect=False, mosaic=0, mixup=0, copy_paste=0, cutmix=0, fliplr=0, flipud=0,
                degrees=1.5, translate=.025, scale=.06, shear=0, perspective=0,
                hsv_h=0, hsv_s=.1, hsv_v=.12, plots=False, save=True, save_period=-1,
                project=str(work), name='run', exist_ok=False, val=True, verbose=False, rle=0, nms=False)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('action', choices=('prepare','train'))
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('--data', type=Path, required=True)
    p.add_argument('--weights', type=Path, required=True)
    p.add_argument('--original', type=Path, required=True)
    p.add_argument('--training-annotations', type=Path,
                   help='Optional separate training label snapshot; source validation identities stay bound to --original.')
    p.add_argument('--human-pages-dir', type=Path,
                   help='Use manually confirmed held-out pages for geometry selection instead of silver coordinates.')
    p.add_argument('--reviewed', type=Path, default=ROOT/'datasets/kangxi-gold/frame-geometry-eval-v1/annotations.json')
    p.add_argument('--device', default='0,1')
    args = p.parse_args()
    (prepare if args.action=='prepare' else train)(args)


if __name__=='__main__':
    main()
