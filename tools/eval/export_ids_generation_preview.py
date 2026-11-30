#!/usr/bin/env python3
"""Publish paginated font-IDS predictions after checking dataset and metric provenance."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import tempfile


def read(path):
    return json.loads(Path(path).read_text())


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def rows(path):
    with Path(path).open() as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, separators=(',', ':')) + '\n')


def verified_records(predictions, references, metrics, data):
    expected = {row['sample_id']: row for row in references}
    seen, output = set(), []
    for row in predictions:
        sid = row['sample_id']
        if sid in seen or sid not in expected:
            raise ValueError('Duplicate or unexpected sample')
        seen.add(sid)
        source = expected[sid]
        if row['codepoint'] != source['codepoint'] or row['image'] != source['image']:
            raise ValueError('Source identity mismatch')
        candidates = row['candidates']
        if len(candidates) > 5 or len({c['ids'] for c in candidates}) != len(candidates):
            raise ValueError('Invalid candidate count')
        if any(not math.isfinite(c['rank_score']) or not math.isfinite(c['log_probability']) for c in candidates):
            raise ValueError('Non-finite score')
        target = source['target_ids']
        top1 = bool(candidates and candidates[0]['ids'] in target) if target else None
        top5 = any(c['ids'] in target for c in candidates) if target else None
        if target:
            if row['references'] != target or row['metrics']['top1'] != top1 or row['metrics']['top5'] != top5:
                raise ValueError('Prediction metrics/references mismatch')
        elif any(row[key] != source[key] for key in ('image_sha256', 'font_sha256')):
            raise ValueError('Plane F provenance mismatch')
        image = (data / source['image']).resolve()
        if not image.is_relative_to(data.resolve()) or digest(image) != source['image_sha256']:
            raise ValueError('Image hash mismatch or unsafe path')
        output.append({'sample_id': sid, 'codepoint': row['codepoint'],
                       'image': f'images/{sid}.png', 'references': target,
                       'candidates': candidates, 'hit_top1': top1, 'hit_top5': top5,
                       'status': 'proposed_unverified' if not target else 'heldout_reference',
                       'known_leaves': row.get('metrics', {}).get('known'),
                       'source_image': str(image)})
    if seen != set(expected):
        raise ValueError('Missing predictions')
    if metrics:
        count = len(output)
        if metrics['samples'] != count:
            raise ValueError('Metrics sample count mismatch')
        for name in ('top1', 'top5'):
            actual = sum(r[f'hit_{name}'] for r in output) / count
            if abs(actual - metrics[name]) > 1e-9:
                raise ValueError(f'Metrics mismatch: {name}; snapshot may be inconsistent')
    return sorted(output, key=lambda r: int(r['codepoint'][2:], 16))


def publish(data, runs, comparison, public, version):
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', version):
        raise ValueError('Invalid version')
    manifest_hash = digest(data / 'manifest.json')
    manifest = read(data / 'manifest.json')
    reference_sets = {}
    def reference(split):
        table = 'targets-planef.jsonl' if split == 'planef' else split + '.jsonl'
        if table not in reference_sets:
            if digest(data / table) != manifest['tables'][table]['sha256']:
                raise ValueError('Dataset table changed')
            reference_sets[table] = rows(data / table)
        return reference_sets[table]
    jobs, models = [], []
    for run in runs:
        identity = read(run / 'dataset-identity.json')
        if identity['manifest_sha256'] != manifest_hash:
            raise ValueError('Run dataset mismatch')
        config, best = read(run / 'config.json'), read(run / 'best-metrics.json')
        models.append({'run_name': run.name, 'backbone': config['backbone'], 'epoch': best['epoch'],
                       'validation': best['validation']['groups'],
                       'training_state': read(run / 'status.json')})
        jobs.append({'key': 'validation-' + config['backbone'], 'label': config['backbone'] + ' · 验证集',
                     'split': 'validation', 'backbone': config['backbone'], 'epoch': best['epoch'],
                     'metrics': best['validation']['groups'], 'file': run / 'validation-best.jsonl'})
    summary = read(comparison / 'summary.json') if comparison else None
    if summary:
        for name, result in summary['test_results'].items():
            if result['dataset_identity']['manifest_sha256'] != manifest_hash:
                raise ValueError('Test dataset mismatch')
            jobs.append({'key': 'test-' + result['backbone'], 'label': result['backbone'] + ' · 测试集',
                         'split': 'test', 'backbone': result['backbone'], 'epoch': result['checkpoint_epoch'],
                         'metrics': result['metrics']['groups'],
                         'file': comparison / f'{name}-test/predictions.jsonl'})
        result = summary['planef']
        if result['dataset_identity']['manifest_sha256'] != manifest_hash:
            raise ValueError('Prediction dataset mismatch')
        if digest(comparison / 'planef/predictions.jsonl') != summary['planef_predictions_sha256']:
            raise ValueError('Plane F prediction file changed')
        jobs.insert(0, {'key': 'planef', 'label': 'Plane F · 待确认候选', 'split': 'planef',
                        'backbone': result['backbone'], 'epoch': result['checkpoint_epoch'],
                        'metrics': None, 'file': comparison / 'planef/predictions.jsonl'})
    versions = public / 'versions'
    versions.mkdir(parents=True, exist_ok=True)
    destination = versions / version
    if destination.exists():
        raise ValueError('Preview version already exists')
    temporary = Path(tempfile.mkdtemp(prefix='.building-', dir=versions))
    try:
        datasets, image_ids = [], set()
        for job in jobs:
            records = verified_records(rows(job['file']), reference(job['split']),
                                       job['metrics']['all'] if job['metrics'] else None, data)
            index = []
            for i, row in enumerate(records):
                source = Path(row.pop('source_image'))
                if row['sample_id'] not in image_ids:
                    image_ids.add(row['sample_id'])
                    (temporary / 'images').mkdir(exist_ok=True)
                    shutil.copyfile(source, temporary / row['image'])
                index.append({'sample_id': row['sample_id'], 'codepoint': row['codepoint'],
                              'search': ' '.join([row['codepoint'], chr(int(row['codepoint'][2:], 16)),
                                                  *row['references'], *[c['ids'] for c in row['candidates']]]),
                              'hit': row['hit_top1'], 'known': row['known_leaves'],
                              'shard': i // 256, 'score': row['candidates'][0]['rank_score'] if row['candidates'] else None})
            for start in range(0, len(records), 256):
                write(temporary / job['key'] / f'{start // 256}.json', records[start:start + 256])
            write(temporary / job['key'] / 'index.json', index)
            datasets.append({k: v for k, v in job.items() if k != 'file'} | {'samples': len(records)})
        exported = {'schema': 'guji-font-ids-preview/1', 'version': version,
                    'asset_base': f'versions/{version}/',
                    'exported_at': datetime.now(timezone.utc).isoformat(),
                    'dataset_manifest_sha256': manifest_hash, 'models': models, 'datasets': datasets,
                    'stage': 'completed' if summary else 'training_snapshot',
                    'selected_run': summary['selection']['selected_run'] if summary else None,
                    'planef_target_count': manifest['summary']['prediction_samples'],
                    'notes': 'Plane F 无整套真值；生成分数不是准确率，IDS 拼合图仅作结构示意。'}
        write(temporary / 'manifest.json', exported)
        temporary.rename(destination)
        write(public / 'manifest.next.json', exported)
        (public / 'manifest.next.json').replace(public / 'manifest.json')
    except Exception:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    return exported


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--runs', type=Path, nargs='+', required=True)
    parser.add_argument('--comparison', type=Path)
    parser.add_argument('--public', type=Path, required=True)
    parser.add_argument('--version', required=True)
    args = parser.parse_args()
    result = publish(args.data, args.runs, args.comparison, args.public, args.version)
    print(json.dumps({'stage': result['stage'], 'version': args.version,
                      'datasets': [(d['key'], d['samples']) for d in result['datasets']]}))


if __name__ == '__main__':
    main()
