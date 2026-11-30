#!/usr/bin/env python3
"""Create an immutable training snapshot with 30 human-confirmed train labels.

The v1 source remains untouched. This script validates the review records and
builds a new annotations/export directory for an isolated training experiment.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = ROOT/'datasets/kangxi-gold/frame-full-v1/annotations.json'
DEFAULT_BATCH = ROOT/'datasets/kangxi-gold/frame-training-audit-v1/annotations.json'
DEFAULT_REVIEWS = ROOT/'datasets/kangxi-gold/frame-training-audit-v1/reviews/pages'
DEFAULT_SOURCE_DATA = ROOT/'var/datasets/kangxi-frame-full-v1'
DEFAULT_ANNOTATIONS_OUT = ROOT/'datasets/kangxi-gold/frame-full-human30-v2/annotations.json'
DEFAULT_DATA_OUT = ROOT/'var/datasets/kangxi-frame-full-human30-v2'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def pose_label(row):
    q = np.asarray(row['body_quad'], dtype=float) / [row['width'], row['height']]
    lo, hi = q.min(0), q.max(0)
    values = [0, *((lo+hi)/2), *(hi-lo)]
    for point, visibility in zip(q, row['point_status']):
        values.extend([*point, 2 if visibility == 'visible' else 1])
    return ' '.join(f'{value:.8f}' for value in values)+'\n'


def validate_quad(q, row):
    q = np.asarray(q, dtype=float)
    if q.shape != (4, 2) or not np.isfinite(q).all():
        raise ValueError(f'Invalid four-corner geometry on @{row["page"]}')
    if (q < 0).any() or (q >= [row['width'], row['height']]).any():
        raise ValueError(f'Corner outside image on @{row["page"]}')
    edges = np.roll(q, -1, axis=0)-q
    next_edges = np.roll(edges, -1, axis=0)
    if not (edges[:, 0]*next_edges[:, 1]-edges[:, 1]*next_edges[:, 0] > 0).all():
        raise ValueError(f'Non-convex geometry on @{row["page"]}')
    if not (q[:2, 1].max() < q[2:, 1].min() and q[[0, 3], 0].max() < q[[1, 2], 0].min()):
        raise ValueError(f'Wrong TL/TR/BR/BL order on @{row["page"]}')


def build(source=DEFAULT_SOURCE, batch=DEFAULT_BATCH, reviews=DEFAULT_REVIEWS,
          source_data=DEFAULT_SOURCE_DATA, annotations_out=DEFAULT_ANNOTATIONS_OUT,
          data_out=DEFAULT_DATA_OUT, attestation='User confirmed all 30 training audit pages were manually reviewed on 2026-11-28.'):
    if annotations_out.exists() or data_out.exists():
        raise ValueError('Human-reviewed v2 output already exists; use a new version.')
    source_payload = json.loads(source.read_text())
    batch_payload = json.loads(batch.read_text())
    if batch_payload.get('review_context') != 'training_label_audit':
        raise ValueError('Unexpected review batch context.')
    source_hash, batch_hash = sha(source), sha(batch)
    if batch_payload.get('source_annotations_sha256') != source_hash:
        raise ValueError('Audit batch no longer binds to the frozen training annotations.')
    source_by_page = {row['page']: row for row in source_payload['pages']}
    batch_by_page = {row['page']: row for row in batch_payload['pages']}
    record_files = sorted(reviews.glob('*.json'))
    if len(record_files) != len(batch_by_page) or len(batch_by_page) != 30:
        raise ValueError('Expected exactly 30 reviewed training pages.')

    revised = {page: dict(row) for page, row in source_by_page.items()}
    record_hashes = {}
    deltas = []
    for path in record_files:
        review = json.loads(path.read_text())
        page = review.get('page')
        frozen = source_by_page.get(page)
        sample = batch_by_page.get(page)
        if frozen is None or sample is None or path.stem != f'{page:04d}':
            raise ValueError(f'Unexpected review file: {path.name}')
        if review.get('source_annotations_sha256') != batch_hash:
            raise ValueError(f'Review page @{page} is not bound to this audit batch.')
        record_digest = hashlib.sha256(json.dumps(frozen, ensure_ascii=False, sort_keys=True,
                                                  separators=(',', ':')).encode()).hexdigest()
        for key in ('image', 'image_sha256', 'split', 'source_group'):
            if review.get(key) != frozen.get(key) or sample.get(key) != frozen.get(key):
                raise ValueError(f'{key} mismatch on page @{page}.')
        if sample.get('source_record_sha256') != record_digest or sample.get('body_quad') != frozen['body_quad']:
            raise ValueError(f'Frozen audit sample does not match source labels on page @{page}.')
        if frozen['split'] != 'train' or review.get('training_allowed') is not False:
            raise ValueError(f'Page @{page} is not a protected training-only audit record.')
        if review.get('status') != 'confirmed' or review.get('corner_confirmed') != [True]*4:
            raise ValueError(f'Page @{page} is not fully confirmed.')
        if review.get('boundary_policy') != frozen['boundary_policy']:
            raise ValueError(f'Boundary policy mismatch on page @{page}.')
        if review.get('spine_side') not in ('left', 'right'):
            raise ValueError(f'Fish-tail side is missing or invalid on page @{page}.')
        validate_quad(review.get('body_quad'), frozen)

        old_q = np.asarray(frozen['body_quad'], dtype=float)
        new_q = np.asarray(review['body_quad'], dtype=float)
        distances = np.linalg.norm(new_q-old_q, axis=1)
        record_hashes[path.name] = sha(path)
        deltas.append({'page': page, 'corner_distances_px': distances.round(3).tolist(),
                       'max_corner_delta_px': float(distances.max()),
                       'mean_corner_delta_px': float(distances.mean()),
                       'spine_side_changed': review['spine_side'] != frozen['spine_side']})

        row = revised[page]
        row.update(body_quad=review['body_quad'], spine_side=review['spine_side'],
                   point_status=['inferred', 'visible', 'visible', 'inferred'] if review['spine_side'] == 'left'
                   else ['visible', 'inferred', 'inferred', 'visible'],
                   annotation_source='human_confirmed_training_audit_v1',
                   review_status='human_reviewed', human_review_status='confirmed',
                   review_provenance={'context': 'training_label_audit', 'batch_annotations_sha256': batch_hash,
                                      'record_sha256': record_hashes[path.name],
                                      'reviewer_field': review.get('reviewer', ''),
                                      'chat_attestation': attestation})

    payload = dict(source_payload)
    payload.update(dataset_id='kangxi-frame-full-human30-v2', parent_dataset_id=source_payload.get('dataset_id'),
                   parent_annotations_sha256=source_hash,
                   quality_note='The v1 training labels are retained except 30 train pages replaced with separately confirmed human geometry. Review record hashes and source context are recorded per page. Validation/test labels and splits are unchanged.',
                   human_review={'batch_annotations_sha256': batch_hash, 'pages': sorted(record_hashes),
                                 'review_record_sha256': record_hashes, 'attestation': attestation,
                                 'training_use': 'Applied only to a new v2 training snapshot; v1 and audit records remain immutable.'},
                   pages=[revised[row['page']] for row in source_payload['pages']])
    annotation_text = json.dumps(payload, ensure_ascii=False, indent=2)+'\n'

    source_images = source_data/'images'
    if not source_images.is_dir():
        raise ValueError('Source exported images are unavailable.')
    # Copy the 454 MB image snapshot byte-identically; labels are separate files.
    data_out.mkdir(parents=True)
    try:
        for part in ('images', 'labels'):
            for split_dir in sorted((source_data/part).iterdir()):
                if not split_dir.is_dir():
                    continue
                target_dir = data_out/part/split_dir.name
                target_dir.mkdir(parents=True, exist_ok=True)
                for file in split_dir.iterdir():
                    target = target_dir/file.name
                    if part == 'images':
                        shutil.copy2(file, target)
                    else:
                        shutil.copy2(file, target)
        for row in source_payload['pages']:
            image = data_out/'images'/row['split']/row['image']
            if sha(image) != row['image_sha256']:
                raise ValueError(f'Source image hash mismatch on page @{row["page"]}.')
        label_pages = {r['page']: r for r in payload['pages'] if r['split'] == 'train'}
        for page in sorted(batch_by_page):
            row = label_pages[page]
            label = data_out/'labels/train'/f'{page:04d}.txt'
            label.write_text(pose_label(row))
        (data_out/'annotations.json').write_text(annotation_text)
        shutil.copy2(source_data/'data.json', data_out/'data.json')
        counts = {'pages': len(payload['pages']), **dict(Counter(row['split'] for row in payload['pages']))}
        build_info = {'dataset_id': payload['dataset_id'], 'counts': counts,
                      'parent_annotations_sha256': source_hash, 'annotations_sha256': sha(data_out/'annotations.json'),
                      'human_batch_annotations_sha256': batch_hash, 'human_review_pages': sorted(record_hashes),
                      'record_hashes': record_hashes,
                      'review_deltas': deltas,
                      'export_note': 'Source images copied byte-identically; all labels copied to an isolated directory and 30 train labels regenerated from confirmed geometry.'}
        (data_out/'build.json').write_text(json.dumps(build_info, ensure_ascii=False, indent=2)+'\n')
        annotations_out.parent.mkdir(parents=True, exist_ok=True)
        annotations_out.write_text(annotation_text)
    except Exception:
        shutil.rmtree(data_out, ignore_errors=True)
        raise
    print(json.dumps({'dataset_id': payload['dataset_id'], 'annotations': str(annotations_out),
                      'data': str(data_out), 'counts': counts,
                      'changed_page_max_corner_delta_px': sorted(deltas, key=lambda r:r['max_corner_delta_px'], reverse=True),
                      'reviewers_recorded': sorted({json.loads((reviews/name).read_text()).get('reviewer', '') for name in record_hashes}),
                      'manual_review_attestation': attestation}, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, default=DEFAULT_SOURCE)
    parser.add_argument('--batch', type=Path, default=DEFAULT_BATCH)
    parser.add_argument('--reviews', type=Path, default=DEFAULT_REVIEWS)
    parser.add_argument('--source-data', type=Path, default=DEFAULT_SOURCE_DATA)
    parser.add_argument('--annotations-out', type=Path, default=DEFAULT_ANNOTATIONS_OUT)
    parser.add_argument('--data-out', type=Path, default=DEFAULT_DATA_OUT)
    parser.add_argument('--attestation', default='User confirmed all 30 training audit pages were manually reviewed on 2026-11-28.')
    args = parser.parse_args()
    build(args.source, args.batch, args.reviews, args.source_data, args.annotations_out, args.data_out, args.attestation)


if __name__ == '__main__':
    main()
