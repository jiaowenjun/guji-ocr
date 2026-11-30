#!/usr/bin/env python3
"""Finalize reviewed decisions and export a bounded, auditable YOLO pose dataset."""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import numpy as np
from build_frame_dataset import ROOT, SOURCE, OUT, POLICY, allowed_pages, sha


def validate(rows, exclusions, source):
    allowed = {r['page']: r for r in source}
    combined = rows+exclusions
    if len(combined) != len(allowed) or {r['page'] for r in combined} != set(allowed):
        raise ValueError('Included and excluded pages must partition the frozen scope.')
    groups, hashes = {}, {}
    for row in combined:
        original = allowed[row['page']]
        if row['image_sha256'] != original['sha256']:
            raise ValueError('Image identity mismatch.')
        if row['status'] != 'first':
            raise ValueError('Draft page outside authorized scope.')
    for row in rows:
        if row['page_type'] in ('blank', 'cover', 'blank_or_cover'):
            raise ValueError('Excluded page type entered dataset.')
        if row['split'] not in ('train', 'val', 'test'):
            raise ValueError('Invalid split.')
        for registry, key in ((groups, row['source_group']), (hashes, row['image_sha256'])):
            if key in registry and registry[key] != row['split']:
                raise ValueError('Split leakage.')
            registry[key] = row['split']
        if row['split'] != 'train' and row['review_status'] != 'agent_visual_reviewed':
            raise ValueError('Held-out labels require visual review.')
        if row.get('proposal_issues') and row['review_status'] != 'agent_visual_reviewed':
            raise ValueError('Flagged candidate requires visual review.')
        q = np.asarray(row['body_quad'], float)
        if q.shape != (4, 2) or not np.isfinite(q).all() or not (q >= 0).all() or not (q < [row['width'], row['height']]).all():
            raise ValueError('Invalid coordinates.')
        edges = np.roll(q, -1, axis=0)-q
        next_edges = np.roll(edges, -1, axis=0)
        if not (edges[:, 0]*next_edges[:, 1]-edges[:, 1]*next_edges[:, 0] > 0).all():
            raise ValueError('Non-convex or misordered corners.')
        if not (q[:2, 1].max() < q[2:, 1].min() and q[[0, 3], 0].max() < q[[1, 2], 0].min()):
            raise ValueError('Wrong TL/TR/BR/BL ordering.')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--source', type=Path, default=SOURCE)
    p.add_argument('--proposals', type=Path, default=OUT/'proposals.json')
    p.add_argument('--decisions', type=Path, default=ROOT/'datasets/kangxi-gold/frame-full-v1/review-decisions.json')
    p.add_argument('--annotations', type=Path, default=ROOT/'datasets/kangxi-gold/frame-full-v1/annotations.json')
    p.add_argument('--output', type=Path, default=OUT)
    a = p.parse_args()
    source = allowed_pages(a.source, 982)
    proposed = json.loads(a.proposals.read_text())
    decisions = json.loads(a.decisions.read_text())
    if proposed['source_manifest_sha256'] != sha(a.source) or decisions['proposals_sha256'] != sha(a.proposals):
        raise ValueError('Stale proposals or review decisions.')
    by_id = {r['page']: r for r in decisions['pages']}
    if len(by_id) != len(decisions['pages']) or set(by_id) != {r['page'] for r in source}:
        raise ValueError('Review decisions must cover exactly the frozen scope.')
    rows, excluded = [], []
    for candidate in proposed['pages']:
        d = by_id[candidate['page']]
        r = {k: candidate[k] for k in ('page', 'image', 'image_sha256', 'width', 'height', 'status', 'source_group')}
        r.update(d)
        if d['action'] == 'exclude':
            excluded.append(r)
            continue
        if d['action'] not in ('accept_reviewed', 'accept_machine_candidate'):
            raise ValueError('Unknown decision.')
        group = r['page']//20*20
        r['split'] = 'val' if group in decisions['validation_group_starts'] else 'test' if group in decisions['test_group_starts'] else 'train'
        r.update(body_quad=d.get('body_quad', candidate['body_quad']), spine_side=d.get('spine_side', candidate['spine_side']),
                 proposal_issues=candidate['issues'], boundary_policy=POLICY,
                 review_status='agent_visual_reviewed' if d['action']=='accept_reviewed' else 'machine_proposed',
                 human_review_status='pending')
        r['point_status'] = ['inferred', 'visible', 'visible', 'inferred'] if r['spine_side']=='left' else ['visible', 'inferred', 'inferred', 'visible']
        rows.append(r)
    validate(rows, excluded, source)
    payload = {'schema_version': 1, 'dataset_id': 'kangxi-frame-full-v1',
               'source_manifest_sha256': sha(a.source), 'proposals_sha256': sha(a.proposals),
               'review_decisions_sha256': sha(a.decisions), 'boundary_policy': POLICY,
               'quality_note': 'Machine candidate training labels plus agent visual review; no independent human gold verification.',
               'counts': {'source': len(source), 'excluded': len(excluded), 'included': len(rows), **dict(Counter(r['split'] for r in rows))},
               'pages': rows, 'excluded': excluded}
    # A new export must not retain images removed by a later scope change.
    for part in ('images', 'labels'):
        if (a.output/part).exists():
            raise ValueError('Export already exists; use a fresh output directory.')
    manifest = ROOT/'datasets/kangxi-gold/manifest.json'
    images = (manifest.parent/json.loads(manifest.read_text())['images_dir']).resolve()
    for r in rows:
        origin = images/r['image']
        if sha(origin) != r['image_sha256']:
            raise ValueError(f"Source changed: {r['page']}")
        for part in ('images', 'labels'):
            (a.output/part/r['split']).mkdir(parents=True, exist_ok=True)
        shutil.copy2(origin, a.output/'images'/r['split']/r['image'])
        q = np.asarray(r['body_quad'])/[r['width'], r['height']]
        lo, hi = q.min(0), q.max(0)
        values = [0, *((lo+hi)/2), *(hi-lo)]
        for point, visibility in zip(q, r['point_status']):
            values.extend([*point, 2 if visibility=='visible' else 1])
        (a.output/'labels'/r['split']/f"{r['page']:04d}.txt").write_text(' '.join(f'{x:.8f}' for x in values)+'\n')
    serialized = json.dumps(payload, ensure_ascii=False, indent=2)+'\n'
    a.annotations.write_text(serialized)
    (a.output/'annotations.json').write_text(serialized)
    data = {'path': '.', 'train': 'images/train', 'val': 'images/val', 'test': 'images/test',
            'names': ['body_frame'], 'kpt_shape': [4, 3], 'flip_idx': [1, 0, 3, 2],
            'kpt_names': {0: ['TL', 'TR', 'BR', 'BL']}, 'kpt_oks_sigmas': [.25]*4}
    (a.output/'data.json').write_text(json.dumps(data, indent=2)+'\n')
    (a.output/'build.json').write_text(json.dumps({'counts': payload['counts'], 'annotations_sha256': sha(a.annotations),
                                                 'exporter_sha256': sha(__file__), 'image_hashes_checked': len(rows)}, indent=2)+'\n')
    print(json.dumps(payload['counts']))


if __name__ == '__main__':
    main()
