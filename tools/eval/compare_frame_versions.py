#!/usr/bin/env python3
"""Compare saved downstream results from two model versions, without inference.

Requires identical pages, source images, rule outputs and pipeline provenance.
This reports agreement, not OCR accuracy or independently verified correctness.
"""
import argparse
import importlib.util
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text())


def version_names(value):
    """The existing pairwise helper names its operands rules/yolo; relabel them."""
    if isinstance(value, dict):
        return {k.replace('rules', 'baseline').replace('yolo', 'candidate'): version_names(v)
                for k, v in value.items()}
    if isinstance(value, list):
        return [version_names(v) for v in value]
    return value


def compare_versions(baseline, candidate, helper):
    a, b = (read(p/'summary.json') for p in (baseline, candidate))
    for key in ('annotation_sha256', 'pipeline_sha256', 'script_sha256', 'frame_spec'):
        if a[key] != b[key]:
            raise ValueError(f'Comparison provenance differs: {key}')
    if helper.sha(helper.__file__) != a['script_sha256']:
        raise ValueError('Use the same frozen comparison helper as both inference runs')
    ai = {r['page']: r for r in a['page_index']}
    bi = {r['page']: r for r in b['page_index']}
    if len(ai) != len(a['page_index']) or len(bi) != len(b['page_index']) or ai.keys() != bi.keys():
        raise ValueError('Different or duplicated pages')
    if not ai:
        raise ValueError('No comparison pages')
    records = []
    # Frame metadata are part of the rule result. Only elapsed runtime is ignored.
    clean = lambda result: {k: v for k, v in result.items() if k != 'wall_s'}
    for page in sorted(ai):
        if any(ai[page][k] != bi[page][k] for k in ('split', 'image_sha256')):
            raise ValueError(f'Source changed: page {page}')
        filename = f'{page:04d}.json'
        if clean(read(baseline/'rules'/filename)) != clean(read(candidate/'rules'/filename)):
            raise ValueError(f'Rule result changed: page {page}')
        old, new = (read(p/'yolo'/filename) for p in (baseline, candidate))
        row = {'page': page, 'split': ai[page]['split'], 'image_sha256': ai[page]['image_sha256'],
               'rules_ok': old['ok'], 'yolo_ok': new['ok']}
        if old['ok'] and new['ok']:
            row['comparison'] = helper.compare(old, new)
        else:
            row['errors'] = {'baseline': old.get('error'), 'candidate': new.get('error')}
        records.append(row)
    return {
        'note': 'Model-to-model and model-to-rule agreement only; neither is independent gold. No character OCR is evaluated.',
        'baseline_weights_sha256': a['weights_sha256'],
        'candidate_weights_sha256': b['weights_sha256'],
        'pipeline_sha256': a['pipeline_sha256'],
        'script_sha256': a['script_sha256'],
        'source_summaries_sha256': {'baseline': helper.sha(baseline/'summary.json'),
                                    'candidate': helper.sha(candidate/'summary.json')},
        'rules_identical_pages': len(records),
        'model_to_model': version_names({
            'all': helper.summarize(records),
            **{s: helper.summarize([r for r in records if r['split'] == s]) for s in ('val', 'test')}
        }),
        'model_to_rules': {'baseline': a['summaries'], 'candidate': b['summaries']},
        'pages': version_names(records),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--baseline', type=Path, required=True)
    p.add_argument('--candidate', type=Path, required=True)
    p.add_argument('--helper', type=Path, required=True,
                   help='The frozen compare_frame_pipeline.py used for both runs')
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    if args.output.exists():
        raise ValueError('Use a new output path')
    spec = importlib.util.spec_from_file_location('frozen_frame_comparison', args.helper)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    report = compare_versions(args.baseline, args.candidate, helper)
    helper.write(args.output, report)
    print(json.dumps({k: v for k, v in report.items() if k != 'pages'}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
