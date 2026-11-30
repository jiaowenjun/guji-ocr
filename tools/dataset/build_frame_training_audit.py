#!/usr/bin/env python3
"""Build a deterministic, stratified manual-audit batch from frame train labels.

The output is an audit-only snapshot. Confirmed review records remain separate
from the frozen training annotations and are never consumed automatically.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = ROOT / 'datasets/kangxi-gold/frame-full-v1/annotations.json'
DEFAULT_OUTPUT = ROOT / 'datasets/kangxi-gold/frame-training-audit-v1'
SEED = 'frame-training-audit-v1-seed-20261128'
SAMPLE_SIZE = 30


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def stable_key(row):
    return hashlib.sha256(f'{SEED}:{row["page"]}'.encode()).hexdigest()


def choose_diverse(rows, count, chosen):
    """Balance spine sides and prefer source groups not yet represented."""
    pool = [row for row in rows if row['page'] not in chosen]
    picked = []
    while pool and len(picked) < count:
        sides = Counter(entry['row']['spine_side'] for entry in chosen.values())
        side = min(('left', 'right'), key=lambda value: (sides[value], value))
        side_pool = [row for row in pool if row['spine_side'] == side]
        if not side_pool:
            side_pool = pool
        used_groups = {entry['row']['source_group'] for entry in chosen.values()}
        fresh = [row for row in side_pool if row['source_group'] not in used_groups]
        options = fresh or side_pool
        row = min(options, key=stable_key)
        picked.append(row)
        chosen[row['page']] = {'row': row, 'reasons': []}
        pool = [value for value in pool if value['page'] != row['page']]
    return picked


def build(source_path=DEFAULT_SOURCE, output=DEFAULT_OUTPUT):
    if output.exists():
        raise ValueError(f'Audit package already exists: {output}; use a new version')
    source = json.loads(source_path.read_text())
    train = [row for row in source['pages'] if row['split'] == 'train']
    chosen = {}

    special = [row for row in train if row.get('page_type') != 'body']
    unusual = [row for row in train if any(flag != 'separator_support'
                                            for flag in row.get('proposal_issues', []))]
    for row in sorted({row['page']: row for row in special + unusual}.values(), key=lambda r: r['page']):
        reasons = []
        if row in special:
            reasons.append('special_page_type')
        rare = [flag for flag in row.get('proposal_issues', []) if flag != 'separator_support']
        if rare:
            reasons.extend(f'rare_proposal_issue:{flag}' for flag in rare)
        chosen[row['page']] = {'row': row, 'reasons': reasons}

    separator = [row for row in train if 'separator_support' in row.get('proposal_issues', [])]
    selected_separator = choose_diverse(separator, 8, chosen)
    for row in selected_separator:
        chosen[row['page']]['reasons'].append('separator_support_stratum')

    machine = [row for row in train if row.get('review_status') == 'machine_proposed']
    remaining = SAMPLE_SIZE - len(chosen)
    selected_machine = choose_diverse(machine, max(0, remaining), chosen)
    for row in selected_machine:
        chosen[row['page']]['reasons'].append('machine_proposed_representative')

    if len(chosen) < SAMPLE_SIZE:
        remaining = SAMPLE_SIZE - len(chosen)
        selected_more = choose_diverse(train, remaining, chosen)
        for row in selected_more:
            chosen[row['page']]['reasons'].append('representative_fill')
    if len(chosen) != SAMPLE_SIZE:
        raise ValueError(f'Expected {SAMPLE_SIZE} sampled pages, got {len(chosen)}')

    pages = []
    for page in sorted(chosen):
        row = dict(chosen[page]['row'])
        row['tier'] = 'training-audit'
        row['training_allowed'] = False
        row['review_context'] = 'training_label_audit'
        row['sampling_reasons'] = chosen[page]['reasons']
        row['review_note'] = '；'.join(chosen[page]['reasons'])
        row['source_record_sha256'] = hashlib.sha256(
            json.dumps(chosen[page]['row'], ensure_ascii=False, sort_keys=True,
                       separators=(',', ':')).encode()).hexdigest()
        pages.append(row)

    counts = {
        'page_type': dict(Counter(row.get('page_type', 'unknown') for row in pages)),
        'spine_side': dict(Counter(row['spine_side'] for row in pages)),
        'review_status': dict(Counter(row.get('review_status', 'unknown') for row in pages)),
        'source_group': len({row['source_group'] for row in pages}),
        'proposal_issue_pages': sum(bool(row.get('proposal_issues')) for row in pages),
    }
    package = {
        'schema_version': 1,
        'dataset_id': 'kangxi-frame-training-audit-v1',
        'review_context': 'training_label_audit',
        'boundary_policy': source['pages'][0]['boundary_policy'],
        'point_order': ['TL', 'TR', 'BR', 'BL'],
        'source_annotations_sha256': sha(source_path),
        'sample_seed': SEED,
        'sample_size': SAMPLE_SIZE,
        'sampling_policy': 'Include all non-body page types and rare non-separator proposal issues; sample separator-support cases and machine-proposed labels with spine-side balance and source-group diversity. This is a diagnostic, enriched sample, not a prevalence estimate.',
        'counts': counts,
        'training_allowed': False,
        'pages': pages,
    }
    output.mkdir(parents=True)
    (output / 'annotations.json').write_text(json.dumps(package, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'output': str(output), 'source_annotations_sha256': package['source_annotations_sha256'],
                      'counts': counts, 'pages': [{'page': row['page'], 'side': row['spine_side'],
                                                    'source_group': row['source_group'],
                                                    'review_status': row['review_status'],
                                                    'reason': row['review_note']} for row in pages]},
                     ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, default=DEFAULT_SOURCE)
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    build(args.source, args.output)


if __name__ == '__main__':
    main()
