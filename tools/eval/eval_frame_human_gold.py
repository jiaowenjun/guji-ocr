#!/usr/bin/env python3
"""Re-score frozen frame checkpoints against manually confirmed page geometry.

This evaluator treats the human review files as an independent revision layer:
it never edits them and never permits these held-out pages into training.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/eval'))
from eval_frame_pilot import convex, geometry, summarize

sys.path.insert(0, str(ROOT / 'tools/train'))
from finetune_frame import predict


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def frozen_selection_record(path, candidate):
    selection = json.loads(path.read_text())
    completion_path = path.parent/'complete.json'
    completion = json.loads(completion_path.read_text())
    if (completion.get('status') != 'complete' or selection.get('test_used_for_selection') is not False or
            completion.get('test_used_for_selection') is not False or
            completion.get('selected') != selection.get('selected')):
        raise ValueError('Experiment selection must be frozen after successful completion, without test use')
    return {'selection': selection, 'selection_sha256': sha(path),
            'completion': completion, 'completion_sha256': sha(completion_path),
            'candidate_role': ('selected' if sha(candidate) == selection['selected']['sha256']
                               else 'diagnostic_only_not_selected')}


def validate_experiment_reference(selection_path, selection_record, record_hashes, source_hash, original_hash):
    protocol_path = selection_path.parent/'protocol.json'
    protocol = json.loads(protocol_path.read_text())
    if (sha(protocol_path) != selection_record['selection'].get('protocol_sha256') or
            protocol['reviewed_annotations_sha256'] != source_hash or
            protocol['source_annotations_sha256'] != original_hash):
        raise ValueError('Evaluation references do not match the frozen experiment protocol')
    expected = protocol.get('human_validation_record_hashes')
    if not expected or any(record_hashes.get(name) != digest for name,digest in expected.items()):
        raise ValueError('Human validation records changed after experiment preparation')


def load_confirmed_pages(review_dir, source_annotations, original_annotations, data_dir):
    source_hash = sha(source_annotations)
    original = json.loads(original_annotations.read_text())
    source = json.loads(source_annotations.read_text())
    if source.get('source_annotations_sha256') != sha(original_annotations):
        raise ValueError('Geometry review source no longer binds to original frame annotations')
    original_rows = {row['page']: row for row in original['pages'] if row['split'] in ('val', 'test')}
    source_rows = {row['page']: row for row in source['pages']}
    if set(source_rows) != set(original_rows):
        raise ValueError('Geometry review source scope differs from original held-out pages')

    records = sorted(review_dir.glob('*.json'))
    if len(records) != len(original_rows):
        raise ValueError(f'Expected {len(original_rows)} human review records, found {len(records)}')
    pages = []
    record_hashes = {}
    for path in records:
        row = json.loads(path.read_text())
        page = row.get('page')
        base = original_rows.get(page)
        source_row = source_rows.get(page)
        if base is None or source_row is None:
            raise ValueError(f'Unknown or non-held-out page in {path.name}')
        if path.stem != f'{page:04d}':
            raise ValueError(f'Page filename mismatch: {path.name}')
        if row.get('source_annotations_sha256') != source_hash:
            raise ValueError(f'Wrong source annotation hash on page {page}')
        for key in ('image', 'image_sha256', 'split', 'source_group'):
            if row.get(key) != base.get(key) or row.get(key) != source_row.get(key):
                raise ValueError(f'{key} mismatch on page {page}')
        if row.get('training_allowed') is not False:
            raise ValueError(f'Held-out page {page} is not protected from training')
        if row.get('boundary_policy') != 'coarse_inner_minus_spine_v1':
            raise ValueError(f'Unexpected boundary policy on page {page}')
        if row.get('status') != 'confirmed' or row.get('corner_confirmed') != [True] * 4:
            raise ValueError(f'Page {page} is not fully confirmed')
        q = np.asarray(row.get('body_quad'), dtype=float)
        width, height = base['width'], base['height']
        if not convex(q) or (q < 0).any() or (q >= [width, height]).any():
            raise ValueError(f'Invalid four-corner geometry on page {page}')
        image = data_dir / 'images' / row['split'] / row['image']
        if sha(image) != row['image_sha256']:
            raise ValueError(f'Copied source image hash mismatch on page {page}')
        pages.append({key: base[key] for key in ('page', 'image', 'image_sha256', 'width', 'height',
                                                  'split', 'source_group', 'page_type')})
        pages[-1].update(body_quad=row['body_quad'], spine_side=row['spine_side'],
                         boundary_policy=row['boundary_policy'], training_allowed=False)
        record_hashes[path.name] = sha(path)
    if {row['page'] for row in pages} != set(original_rows):
        raise ValueError('Human review pages contain duplicates or omit held-out pages')
    return pages, record_hashes, source_hash, sha(original_annotations)


def score_pages(rows, predictions):
    lookup = {row['page']: row for row in predictions}
    if len(lookup) != len(predictions) or set(lookup) != {row['page'] for row in rows}:
        raise ValueError('Prediction page coverage does not match the reviewed set')
    scored = []
    for row in rows:
        pred = lookup[row['page']]
        if pred.get('image_sha256') != row['image_sha256'] or pred.get('split') != row['split']:
            raise ValueError(f'Prediction provenance mismatch on page {row["page"]}')
        scored.append({**pred, 'gt_body': True, 'spine_side': row['spine_side'],
                       'image_diagonal': float(np.hypot(row['width'], row['height'])),
                       'geometry': geometry(pred['pred_quad'], row)})

    def grouped(subset):
        if not subset:
            return {'pages': 0, 'summary': None}
        return {'pages': len(subset), 'summary': summarize(subset)}

    return {
        'overall': grouped(scored),
        'by_split': {split: grouped([r for r in scored if r['split'] == split]) for split in ('val', 'test')},
        'by_spine_side': {side: grouped([r for r in scored if r['spine_side'] == side]) for side in ('left', 'right')},
        'pages': scored,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--reviews', type=Path, default=ROOT / 'datasets/kangxi-gold/frame-geometry-human-v1/pages')
    parser.add_argument('--source-annotations', type=Path, default=ROOT / 'datasets/kangxi-gold/frame-geometry-eval-v1/annotations.json')
    parser.add_argument('--original-annotations', type=Path, default=ROOT / 'datasets/kangxi-gold/frame-full-v1/annotations.json')
    parser.add_argument('--data', type=Path, default=ROOT / 'var/datasets/kangxi-frame-full-v1')
    parser.add_argument('--baseline', type=Path, default=ROOT / 'var/models/frame-full/body-frame-full-v1.pt')
    parser.add_argument('--candidate', type=Path, default=ROOT / 'var/frame-finetune/ft60-lr1e4-960-v2/run/weights/last.pt')
    parser.add_argument('--candidate-label', default='rejected_20_epoch_finetune',
                        help='Stable report key for the candidate being evaluated.')
    parser.add_argument('--selection', type=Path,
                        help='Completed experiment selection.json, frozen before test regression scoring.')
    parser.add_argument('--device', default='mps')
    parser.add_argument('--imgsz', type=int, default=960)
    parser.add_argument('--attestation', required=True,
                        help='Human-review provenance statement to preserve in the report.')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.candidate_label == 'yolo60_baseline':
        raise ValueError('Candidate label must differ from the baseline label')
    if args.output.exists():
        raise ValueError('Refusing to overwrite an existing evaluation report')
    selection_record = frozen_selection_record(args.selection, args.candidate) if args.selection else None
    rows, record_hashes, source_hash, original_hash = load_confirmed_pages(
        args.reviews, args.source_annotations, args.original_annotations, args.data)
    if args.selection:
        validate_experiment_reference(args.selection, selection_record, record_hashes, source_hash, original_hash)

    reports = {}
    for label, weights in (('yolo60_baseline', args.baseline), (args.candidate_label, args.candidate)):
        if not weights.is_file():
            raise FileNotFoundError(weights)
        predictions = predict(weights, rows, args.data, args.device, args.imgsz)
        reports[label] = {'weights': str(weights), 'weights_sha256': sha(weights),
                          'metrics': score_pages(rows, predictions)}

    metric_keys = ('corner_mean_px', 'corner_p95_px', 'pass4_pages', 'pass8_pages', 'miss_or_invalid',
                   'spine_edge_p95_px_mean', 'body_removed_fraction_mean',
                   'visible_spine_residual_fraction_mean')

    def metric_summary(model_key, split):
        metrics = reports[model_key]['metrics']
        group = metrics['overall'] if split == 'overall' else metrics['by_split'][split]
        return group['summary']

    deltas = {}
    for split in ('overall', 'val', 'test'):
        a = metric_summary('yolo60_baseline', split)
        b = metric_summary(args.candidate_label, split)
        deltas[split] = {key: (b[key] - a[key] if a[key] is not None and b[key] is not None else None)
                         for key in metric_keys}

    report = {
        'schema_version': 1,
        'purpose': 'Re-score frozen frame checkpoints against the 72 manually confirmed geometry records.',
        'reference': {'review_directory': str(args.reviews), 'source_annotations_sha256': source_hash,
                      'original_annotations_sha256': original_hash, 'page_count': len(rows),
                      'counts_by_split': {split: sum(r['split'] == split for r in rows) for split in ('val', 'test')},
                      'human_review_attestation': args.attestation,
                      'metadata_note': 'Per-page reviewer fields are empty; reviewer identity is not independently recorded in the page files.',
                      'page_record_sha256': record_hashes, 'training_allowed': False,
                      'new_blind_test': False},
        'inference': {'imgsz': args.imgsz, 'device': args.device, 'conf': 0.1, 'max_det': 5,
                      'nms': False, 'rect': True, 'coordinates': 'original-image pixels, TL/TR/BR/BL'},
        'evaluator_sha256': sha(__file__),
        'frozen_experiment_selection': selection_record,
        'models': reports,
        'candidate_minus_baseline': deltas,
        'selection_policy': 'Use validation metrics to guide model changes; test metrics are regression reporting only.',
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    print(json.dumps({
        'output': str(args.output),
        'baseline': {s: metric_summary('yolo60_baseline', s) for s in ('overall', 'val', 'test')},
        'candidate': {s: metric_summary(args.candidate_label, s) for s in ('overall', 'val', 'test')},
        'candidate_minus_baseline': deltas,
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
