#!/usr/bin/env python3
"""Finish the fixed font-IDS comparison after both training jobs exit successfully."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

RUN_NAMES = ['planef-resnet34-20261128-v1', 'planef-densenet121-20261128-v1']


def read(path):
    return json.loads(Path(path).read_text())


def read_rows(path):
    with Path(path).open() as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write(path, value):
    path = Path(path)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def select_by_validation(candidates):
    """No test fields participate in the already specified selection rule."""
    return max(candidates, key=lambda item: (
        item['validation']['groups']['known_leaves']['top1'],
        -item['validation']['groups']['known_leaves']['token_edit'],
        -RUN_NAMES.index(item['run_name']),
    ))['run_name']


def finish(root, output, python, max_wait_seconds):
    output.mkdir(parents=True, exist_ok=False)
    shutil_source = output / Path(__file__).name
    shutil_source.write_bytes(Path(__file__).read_bytes())
    started = time.monotonic()
    status_path = output / 'status.json'
    write(status_path, {'state': 'waiting_for_training', 'runs': RUN_NAMES})
    while True:
        ready = []
        for name in RUN_NAMES:
            run = root / 'runs' / name
            exit_file = root / 'logs' / f'{name}.exitcode'
            if exit_file.exists():
                code = exit_file.read_text().strip()
                if code != '0':
                    raise RuntimeError(f'Training failed: {name}, exit {code}')
                if read(run / 'status.json')['state'] != 'completed':
                    raise RuntimeError(f'Training exit without completion: {name}')
                ready.append(name)
        if len(ready) == len(RUN_NAMES):
            break
        if time.monotonic() - started > max_wait_seconds:
            raise TimeoutError('Training completion wait expired')
        time.sleep(30)
    candidates = []
    for name in RUN_NAMES:
        run = root / 'runs' / name
        best = read(run / 'best-metrics.json')
        candidates.append({'run_name': name, 'checkpoint_epoch': best['epoch'],
                           'checkpoint_sha256': sha256(run / 'best.pt'),
                           'script_sha256': sha256(run / 'ids_generation.py'),
                           'dataset_identity': read(run / 'dataset-identity.json'),
                           'config': read(run / 'config.json'), 'validation': best['validation']})
    if candidates[0]['dataset_identity'] != candidates[1]['dataset_identity']:
        raise ValueError('Datasets differ between runs')
    selected = select_by_validation(candidates)
    selection = {'schema': 'guji-font-ids-final-comparison/1',
                 'selected_at': datetime.now(timezone.utc).isoformat(),
                 'selection_rule': 'known-leaf validation top1, then lower token edit; exact tie uses run order',
                 'selection_uses_test': False, 'selected_run': selected, 'candidates': candidates}
    # Persist selection before opening any test predictions or launching test evaluation.
    write(output / 'selection.json', selection)
    print(json.dumps({'event': 'selected_by_validation', 'run': selected}), flush=True)
    import fcntl
    with ExitStack() as resources:
        for gpu in (0, 1):
            lock = resources.enter_context((root / f'gpu-{gpu}.lock').open('w'))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            used = int(subprocess.check_output(['nvidia-smi', '-i', str(gpu), '--query-gpu=memory.used',
                                               '--format=csv,noheader,nounits'], text=True).strip())
            if used >= 256:
                raise RuntimeError(f'GPU {gpu} occupied ({used} MiB) after training')
        def launch(name, gpu, split):
            run = root / 'runs' / name
            destination = output / (f'{name}-test' if split == 'test' else 'planef')
            command = [str(python), str(run / 'ids_generation.py'), 'evaluate',
                       '--data', str(root / 'data/ids-font-planef-v1'), '--checkpoint', str(run / 'best.pt'),
                       '--split', split, '--output', str(destination), '--batch-size', '32', '--workers', '4']
            env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu), OMP_NUM_THREADS='4',
                       OPENBLAS_NUM_THREADS='1', PYTHONUNBUFFERED='1')
            log = resources.enter_context((output / f'{name}-{split}.log').open('w'))
            process = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT)
            write(output / f'{name}-{split}-command.json', {'argv': command, 'gpu': gpu, 'pid': process.pid})
            return process, destination
        write(status_path, {'state': 'evaluating_test', 'selected_run': selected})
        jobs = [(name, *launch(name, gpu, 'test')) for gpu, name in enumerate(RUN_NAMES)]
        errors, test_results = [], {}
        for name, process, destination in jobs:
            if process.wait() != 0:
                errors.append(name)
            else:
                result = read(destination / 'result.json')
                candidate = next(c for c in candidates if c['run_name'] == name)
                if result['checkpoint_sha256'] != candidate['checkpoint_sha256']:
                    raise RuntimeError('Checkpoint changed after selection')
                test_results[name] = result
        if errors:
            raise RuntimeError(f'Test evaluation failed: {errors}')
        write(output / 'test-comparison.json', {'selection': selection, 'test_results': test_results})
        write(status_path, {'state': 'predicting_planef', 'selected_run': selected})
        process, destination = launch(selected, 0, 'planef')
        if process.wait() != 0:
            raise RuntimeError('Plane F prediction failed')
        result = read(destination / 'result.json')
        chosen = next(c for c in candidates if c['run_name'] == selected)
        if result['checkpoint_sha256'] != chosen['checkpoint_sha256']:
            raise RuntimeError('Checkpoint changed during plane F prediction')
        target_rows = read_rows(root / 'data/ids-font-planef-v1/targets-planef.jsonl')
        expected = {row['sample_id']: row for row in target_rows}
        seen = set()
        for row in read_rows(destination / 'predictions.jsonl'):
            if row['sample_id'] in seen or row['sample_id'] not in expected:
                raise RuntimeError('Duplicate or unexpected prediction')
            source = expected[row['sample_id']]
            if any(row[key] != source[key] for key in ('codepoint', 'image_sha256', 'font_sha256')):
                raise RuntimeError('Prediction provenance mismatch')
            seen.add(row['sample_id'])
        if seen != set(expected) or result['samples'] != len(expected):
            raise RuntimeError('Incomplete plane F predictions')
        summary = {'selection': selection, 'test_results': test_results, 'planef': result,
                   'planef_predictions_sha256': sha256(destination / 'predictions.jsonl'),
                   'planef_rows_verified': len(seen),
                   'completed_at': datetime.now(timezone.utc).isoformat()}
        write(output / 'summary.json', summary)
        write(status_path, {'state': 'completed', 'selected_run': selected, 'planef_samples': len(seen)})
        print(json.dumps({'event': 'completed', 'selected_run': selected, 'planef_samples': len(seen)}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path('/home/tantra/workspace/ids-font-generation'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--python', type=Path, default=Path('/home/tantra/workspace/guji-frame-training/.venv/bin/python'))
    parser.add_argument('--max-wait-seconds', type=int, default=21600)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output exists; inspect it before creating a new run')
    try:
        finish(args.root, args.output, args.python, args.max_wait_seconds)
    except Exception as error:
        if args.output.is_dir():
            write(args.output / 'status.json', {'state': 'failed', 'error': str(error)})
        raise


if __name__ == '__main__':
    main()
