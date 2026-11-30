#!/usr/bin/env python3
"""Fetch a completed fixed comparison and atomically publish the local font preview."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

RUNS = ['planef-resnet34-20261128-v1', 'planef-densenet121-20261128-v1']
REMOTE = '/home/tantra/workspace/ids-font-generation/runs'
COMPARISON = 'comparison-20261128-v1'


def write(path, value):
    path = Path(path)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


def sha256(path):
    value = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def sync(workspace, output, exporter, wait_seconds):
    output.mkdir(parents=True, exist_ok=False)
    status_path = output / 'status.json'
    write(status_path, {'state': 'waiting_for_remote_comparison'})
    started = time.monotonic()
    while True:
        reply = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '126',
                                f'cat {REMOTE}/{COMPARISON}/status.json'], capture_output=True, text=True)
        if reply.returncode == 0:
            status = json.loads(reply.stdout)
            if status['state'] == 'failed':
                raise RuntimeError(f'Remote comparison failed: {status.get("error")}')
            write(status_path, {'state': 'waiting_for_remote_comparison', 'remote': status,
                                'checked_at': datetime.now(timezone.utc).isoformat()})
            if status['state'] == 'completed':
                break
        if time.monotonic() - started > wait_seconds:
            raise TimeoutError('Remote comparison wait expired')
        time.sleep(30)
    write(status_path, {'state': 'syncing_artifacts'})
    comparison = output / COMPARISON
    subprocess.run(['rsync', '-a', f'126:{REMOTE}/{COMPARISON}/', str(comparison) + '/'], check=True)
    run_paths = []
    for name in RUNS:
        local = output / name
        local.mkdir(exist_ok=False)
        for file in ['config.json', 'dataset-identity.json', 'best-metrics.json', 'status.json',
                     'metrics.jsonl', 'validation-best.jsonl', 'ids_generation.py']:
            subprocess.run(['rsync', '-a', f'126:{REMOTE}/{name}/{file}', str(local / file)], check=True)
        run_paths.append(local)
    summary = json.loads((comparison / 'summary.json').read_text())
    selected = summary['selection']['selected_run']
    if selected not in RUNS:
        raise ValueError('Unexpected selected run')
    checkpoint = output / selected / 'best.pt'
    subprocess.run(['rsync', '-a', f'126:{REMOTE}/{selected}/best.pt', str(checkpoint)], check=True)
    expected = next(c['checkpoint_sha256'] for c in summary['selection']['candidates'] if c['run_name'] == selected)
    if sha256(checkpoint) != expected:
        raise ValueError('Downloaded checkpoint hash mismatch')
    write(status_path, {'state': 'publishing_preview', 'selected_run': selected})
    subprocess.run([sys.executable, str(exporter), '--data', str(workspace / 'var/datasets/ids-font-planef-v1'),
                    '--runs', *map(str, run_paths), '--comparison', str(comparison),
                    '--public', str(workspace / 'apps/ids-font-tools/web/public/planef-preview-data'),
                    '--version', 'comparison-20261128-v1'], check=True)
    evidence = workspace / 'docs/research/evidence/2026-11-28-planef-generation-final.json'
    if evidence.exists():
        raise FileExistsError(f'Existing final evidence: {evidence}')
    summary['local_selected_checkpoint'] = str(checkpoint)
    summary['local_prediction_jsonl'] = str(comparison / 'planef/predictions.jsonl')
    summary['local_preview_url'] = 'http://127.0.0.1:5174/planef-preview.html'
    summary['synced_at'] = datetime.now(timezone.utc).isoformat()
    write(evidence, summary)
    write(status_path, {'state': 'completed', 'selected_run': selected,
                        'planef_samples': summary['planef_rows_verified'], 'evidence': str(evidence),
                        'preview': summary['local_preview_url']})
    print(json.dumps({'event': 'published', 'selected_run': selected,
                      'planef_samples': summary['planef_rows_verified']}, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--exporter', type=Path, required=True)
    parser.add_argument('--max-wait-seconds', type=int, default=21600)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Sync output already exists')
    try:
        sync(args.workspace, args.output, args.exporter, args.max_wait_seconds)
    except Exception as error:
        if args.output.is_dir():
            write(args.output / 'status.json', {'state': 'failed', 'error': str(error)})
        raise


if __name__ == '__main__':
    main()
