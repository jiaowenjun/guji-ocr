#!/usr/bin/env python3
"""Export verified checkpoint predictions and a small image sample for the IDS web preview."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import shutil
import sys
from typing import Any

TRAIN_DIR = Path(__file__).resolve().parents[1] / 'train'
sys.path.insert(0, str(TRAIN_DIR))

from ids_retrieval import (  # noqa: E402
    CropDataset,
    _build_model,
    _collate_pairs,
    _encode_candidates,
    _token_tensor,
    make_splits,
    read_jsonl,
    sha256,
)


def _evaluate(model: Any, rows: list[dict[str, Any]], candidates: list[str], candidate_vectors: Any,
              candidate_index: dict[str, int], pair_dir: Path, vocabulary: dict[str, int], pad_id: int,
              max_length: int, image_size: int, batch_size: int, workers: int, device: Any) -> list[dict[str, Any]]:
    import torch
    from torch.utils.data import DataLoader
    from torchvision import transforms

    transform = transforms.Compose([
        transforms.Resize((image_size, image_size)),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    loader = DataLoader(CropDataset(rows, pair_dir, transform), batch_size=batch_size, shuffle=False,
                        num_workers=workers, pin_memory=device.type == 'cuda', collate_fn=_collate_pairs)
    results: list[dict[str, Any]] = []
    offset = 0
    model.eval()
    with torch.no_grad():
        for pixels, targets in loader:
            batch_rows = rows[offset:offset + len(targets)]
            offset += len(targets)
            image_vectors = model(pixels.to(device, non_blocking=True), None, mode='image')
            scores = image_vectors @ candidate_vectors.T
            top_scores, top_indices = scores.topk(min(5, len(candidates)), dim=1)
            top_scores = top_scores.cpu().tolist()
            top_indices = top_indices.cpu().tolist()
            for index, (row, target_ids) in enumerate(zip(batch_rows, targets, strict=True)):
                gold_ids = row.get('evaluation_target_ids', target_ids)
                gold_indices = [candidate_index[ids] for ids in gold_ids if ids in candidate_index]
                rank = None
                if gold_indices:
                    target_score = scores[index, gold_indices].max()
                    rank = int((scores[index] > target_score).sum().item()) + 1
                predictions = [
                    {'ids': candidates[candidate_i], 'cosine_similarity': float(score)}
                    for candidate_i, score in zip(top_indices[index], top_scores[index], strict=True)
                ]
                results.append({
                    'sample_id': row['sample_id'],
                    'image_source': row['image'],
                    'codepoint': row['codepoint'],
                    'character': chr(int(row['codepoint'][2:], 16)),
                    'page': row['source']['page'],
                    'target_ids': gold_ids,
                    'predictions': predictions,
                    'hit_top1': bool(predictions and predictions[0]['ids'] in gold_ids),
                    'hit_top5': any(prediction['ids'] in gold_ids for prediction in predictions),
                    'target_rank': rank,
                })
    if offset != len(rows):
        raise RuntimeError(f'Only processed {offset} of {len(rows)} rows')
    return results


def _metrics(records: list[dict[str, Any]], candidate_count: int) -> dict[str, Any]:
    codepoint_hits: dict[str, list[int]] = {}
    for row in records:
        codepoint_hits.setdefault(row['codepoint'], []).append(int(row['hit_top1']))
    ranks = [row['target_rank'] for row in records if row['target_rank'] is not None]
    count = len(records)
    return {
        'samples': count,
        'candidate_count': candidate_count,
        'target_coverage': sum(row['target_rank'] is not None for row in records) / max(1, count),
        'top1_hit': sum(row['hit_top1'] for row in records) / max(1, count),
        'top5_hit': sum(row['hit_top5'] for row in records) / max(1, count),
        'macro_codepoint_top1_hit': sum(sum(hits) / len(hits) for hits in codepoint_hits.values()) / max(1, len(codepoint_hits)),
        'mean_reciprocal_rank': sum(1 / rank for rank in ranks) / max(1, count),
    }


def _stratified_sample(rows: list[dict[str, Any]], count: int, seed: int) -> list[dict[str, Any]]:
    if len(rows) <= count:
        return sorted(rows, key=lambda row: row['sample_id'])
    hit_fraction = sum(row['hit_top1'] for row in rows) / len(rows)
    desired_hits = min(count, round(count * hit_fraction))
    hits = [row for row in rows if row['hit_top1']]
    misses = [row for row in rows if not row['hit_top1']]
    rng = random.Random(seed)
    selected_hits = rng.sample(hits, min(desired_hits, len(hits)))
    selected_misses = rng.sample(misses, min(count - len(selected_hits), len(misses)))
    selected = selected_hits + selected_misses
    if len(selected) < count:
        remaining = [row for row in rows if row not in selected]
        selected.extend(rng.sample(remaining, count - len(selected)))
    return sorted(selected, key=lambda row: row['sample_id'])


def export(args: argparse.Namespace) -> None:
    import torch
    from torchvision import transforms  # noqa: F401 - catches unsupported runtime before writing output

    pair_dir, reference_dir = args.pairs.resolve(), args.references.resolve()
    checkpoint = torch.load(args.checkpoint, map_location='cpu', weights_only=False)
    provenance = json.loads((args.checkpoint.parent / 'provenance.json').read_text(encoding='utf-8'))
    input_paths = {
        'pair_manifest': pair_dir / 'manifest.json',
        'pairs_jsonl': pair_dir / 'pairs.jsonl',
        'reference_manifest': reference_dir / 'manifest.json',
        'references_jsonl': reference_dir / 'references.jsonl',
    }
    for name, path in input_paths.items():
        expected = provenance['input_hashes'][name]
        actual = sha256(path)
        if actual != expected:
            raise ValueError(f'{name} hash mismatch: expected {expected}, got {actual}')

    device = torch.device(args.device)
    if device.type == 'cuda' and not torch.cuda.is_available():
        raise RuntimeError(f'CUDA device requested but unavailable: {args.device}')
    pairs = read_jsonl(pair_dir / 'pairs.jsonl')
    references = read_jsonl(reference_dir / 'references.jsonl')
    splits = make_splits(pairs, references, checkpoint['config']['seed'])
    vocabulary = checkpoint['vocabulary']
    max_length = int(checkpoint['state_dict']['position_embedding'].shape[1])
    model = _build_model(len(vocabulary), max_length, checkpoint['config']['embedding_dim'], pretrained=False)
    model.load_state_dict(checkpoint['state_dict'], strict=True)
    model.to(device).eval()
    candidates = splits['all_candidate_ids']
    candidate_vectors, candidate_index = _encode_candidates(
        model, candidates, vocabulary, vocabulary['[PAD]'], max_length, device)

    outputs: dict[str, list[dict[str, Any]]] = {}
    metrics: dict[str, dict[str, Any]] = {}
    for name, rows in (('page_holdout', splits['page_eval']), ('codepoint_holdout', splits['codepoint_eval'])):
        predictions = _evaluate(model, rows, candidates, candidate_vectors, candidate_index, pair_dir,
                                vocabulary, vocabulary['[PAD]'], max_length, args.image_size,
                                args.batch_size, args.workers, device)
        metrics[name] = _metrics(predictions, len(candidates))
        expected_name = 'page_holdout' if name == 'page_holdout' else 'codepoint_holdout_full_library'
        expected = checkpoint['metrics'][expected_name]
        for key in ('top1_hit', 'top5_hit', 'mean_reciprocal_rank'):
            if abs(metrics[name][key] - expected[key]) > 1e-6:
                raise RuntimeError(f'Recomputed {name}.{key} differs from checkpoint metrics: '
                                   f'{metrics[name][key]} != {expected[key]}')
        outputs[name] = _stratified_sample(predictions, args.samples_per_split,
                                           args.seed + (0 if name == 'page_holdout' else 1))

    args.output.mkdir(parents=True, exist_ok=True)
    crop_dir = args.output / 'crops'
    crop_dir.mkdir(exist_ok=True)
    for rows in outputs.values():
        for row in rows:
            source = pair_dir / row.pop('image_source')
            filename = f"{row['sample_id']}{source.suffix.lower()}"
            shutil.copy2(source, crop_dir / filename)
            row['image'] = f'{args.image_url_prefix.rstrip("/")}/{filename}'

    payload = {
        'schema': 'guji-image-ids-prediction-showcase/1',
        'experiment': {
            'name': args.checkpoint.parent.name,
            'selected_epoch': checkpoint['epoch'],
            'seed': checkpoint['config']['seed'],
            'candidate_count': len(candidates),
            'image_size': checkpoint['config']['image_size'],
            'embedding_dim': checkpoint['config']['embedding_dim'],
            'weak_label_caveat': checkpoint['config']['weak_label_caveat'],
        },
        'metrics': metrics,
        'sample_policy': 'Random within Top-1 hit/miss strata; stratum proportions follow the full split.',
        'samples': outputs,
    }
    (args.output / 'predictions.json').write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(json.dumps({
        'output': str(args.output),
        'counts': {name: len(rows) for name, rows in outputs.items()},
        'metrics': metrics,
        'checkpoint_epoch': checkpoint['epoch'],
    }, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pairs', type=Path, required=True)
    parser.add_argument('--references', type=Path, required=True)
    parser.add_argument('--checkpoint', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--device', default='cuda:0')
    parser.add_argument('--image-size', type=int, default=128)
    parser.add_argument('--batch-size', type=int, default=64)
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--samples-per-split', type=int, default=48)
    parser.add_argument('--seed', type=int, default=20261128)
    parser.add_argument('--image-url-prefix', default='/model-preview/crops')
    export(parser.parse_args())


if __name__ == '__main__':
    main()
