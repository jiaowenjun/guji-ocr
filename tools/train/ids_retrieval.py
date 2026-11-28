#!/usr/bin/env python3
"""Train and evaluate an image-to-IDS dual-encoder retrieval baseline."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import random
import time
from typing import Any

from PIL import Image

SCHEMA = 'guji-image-ids-retrieval/1'


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def tokenize_ids(sequence: str) -> list[str]:
    tokens, i = [], 0
    while i < len(sequence):
        if sequence[i] == '&':
            end = sequence.find(';', i + 1)
            if end >= 0:
                tokens.append(sequence[i:end + 1])
                i = end + 1
                continue
        tokens.append(sequence[i])
        i += 1
    return tokens


def leaf_components(tree: dict[str, Any]) -> set[str]:
    if 'char' in tree:
        return {tree['char']}
    if 'entity' in tree:
        return {tree['entity']}
    return set().union(*(leaf_components(child) for child in tree.get('children', [])))


def _hash_fraction(value: str) -> float:
    prefix = hashlib.sha256(value.encode('utf-8')).hexdigest()[:8]
    return int(prefix, 16) / 0xFFFFFFFF


def make_splits(rows: list[dict[str, Any]], references: list[dict[str, Any]], seed: int,
                page_fraction: float = 0.2, codepoint_fraction: float = 0.2) -> dict[str, Any]:
    pages = sorted({row['source']['page'] for row in rows},
                   key=lambda page: (_hash_fraction(f'page:{seed}:{page}'), page))
    page_count = max(1, min(len(pages) - 1, round(len(pages) * page_fraction)))
    page_holdout = set(pages[:page_count])
    codepoints = sorted({row['codepoint'] for row in rows})
    codepoint_holdout = {cp for cp in codepoints
                         if _hash_fraction(f'codepoint:{seed}:{cp}') < codepoint_fraction}
    if not codepoint_holdout:
        codepoint_holdout.add(min(codepoints, key=lambda cp: _hash_fraction(f'codepoint:{seed}:{cp}')))
    if len(codepoint_holdout) == len(codepoints):
        codepoint_holdout.remove(max(codepoints, key=lambda cp: _hash_fraction(f'codepoint:{seed}:{cp}')))

    train = [row for row in rows if row['source']['page'] not in page_holdout
             and row['codepoint'] not in codepoint_holdout]
    train_codepoints = {row['codepoint'] for row in train}
    page_eval = [row for row in rows if row['source']['page'] in page_holdout
                 and row['codepoint'] in train_codepoints]
    page_eval_unseen_codepoint = sum(row['source']['page'] in page_holdout
                                     and row['codepoint'] not in train_codepoints for row in rows)
    train_ids = {ids for row in train for ids in row['target_ids']}
    trees = {}
    for row in references:
        for candidate in row['ids_candidates']:
            if candidate['status'] == 'supported_tree':
                trees[candidate['ids']] = candidate['tree']
    train_leaves = set().union(*(leaf_components(trees[ids]) for ids in train_ids if ids in trees))

    codepoint_eval = []
    codepoint_eval_excluded = 0
    for row in rows:
        if row['source']['page'] in page_holdout or row['codepoint'] not in codepoint_holdout:
            continue
        eligible = [ids for ids in row['target_ids'] if ids in trees and leaf_components(trees[ids]) <= train_leaves]
        if not eligible:
            codepoint_eval_excluded += 1
            continue
        codepoint_eval.append({**row, 'evaluation_target_ids': eligible})

    if not train or not page_eval or not codepoint_eval:
        raise ValueError(f'Insufficient split rows: train={len(train)}, page_eval={len(page_eval)}, '
                         f'codepoint_eval={len(codepoint_eval)}')
    component_candidate_ids = sorted(ids for ids, tree in trees.items()
                                     if leaf_components(tree) <= train_leaves)
    return {
        'train': train,
        'page_eval': page_eval,
        'codepoint_eval': codepoint_eval,
        'train_ids': sorted(train_ids),
        'all_candidate_ids': sorted(trees),
        'component_candidate_ids': component_candidate_ids,
        'info': {
            'seed': seed,
            'page_holdout_fraction': page_fraction,
            'codepoint_holdout_fraction': codepoint_fraction,
            'heldout_pages': sorted(page_holdout),
            'heldout_codepoints': sorted(codepoint_holdout, key=lambda cp: int(cp[2:], 16)),
            'training_pages': sorted({row['source']['page'] for row in train}),
            'training_codepoints': len(train_codepoints),
            'training_unique_ids': len(train_ids),
            'training_known_leaf_components': len(train_leaves),
            'page_eval_rows': len(page_eval),
            'page_eval_excluded_unseen_codepoint_rows': page_eval_unseen_codepoint,
            'codepoint_eval_rows': len(codepoint_eval),
            'codepoint_eval_excluded_unseen_component_rows': codepoint_eval_excluded,
            'all_library_candidates': len(trees),
            'component_known_candidates': len(component_candidate_ids),
        },
    }


def _pad_square(image: Image.Image, fill: tuple[int, int, int]) -> Image.Image:
    image = image.convert('RGB')
    side = max(image.size)
    canvas = Image.new('RGB', (side, side), fill)
    canvas.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    return canvas


class CropDataset:
    def __new__(cls, rows: list[dict[str, Any]], data_root: Path, transform: Any):
        from torch.utils.data import Dataset

        class _Dataset(Dataset):
            def __init__(self) -> None:
                self.rows = rows
                self.root = data_root
                self.transform = transform

            def __len__(self) -> int:
                return len(self.rows)

            def __getitem__(self, index: int) -> tuple[Any, list[str]]:
                row = self.rows[index]
                with Image.open(self.root / row['image']) as image:
                    pixels = self.transform(_pad_square(image, (220, 190, 157)))
                return pixels, row.get('evaluation_target_ids', row['target_ids'])

        return _Dataset()


def _token_tensor(sequences: list[str], vocabulary: dict[str, int], pad_id: int, max_length: int):
    import torch
    tokenized = [tokenize_ids(sequence)[:max_length] for sequence in sequences]
    width = max(1, max(map(len, tokenized), default=0))
    result = torch.full((len(tokenized), width), pad_id, dtype=torch.long)
    for row, tokens in enumerate(tokenized):
        if tokens:
            result[row, :len(tokens)] = torch.tensor([vocabulary.get(token, 1) for token in tokens])
    return result


def _collate_pairs(batch: list[tuple[Any, list[str]]]) -> tuple[Any, list[list[str]]]:
    import torch
    return torch.stack([item[0] for item in batch]), [item[1] for item in batch]


def _build_model(vocab_size: int, max_length: int, dim: int = 256, pretrained: bool = True):
    import math as math_module
    import torch
    from torch import nn
    from torchvision import models

    class DualEncoder(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            weights = models.DenseNet121_Weights.DEFAULT if pretrained else None
            vision = models.densenet121(weights=weights)
            vision.classifier = nn.Identity()
            self.vision = vision
            self.image_projection = nn.Linear(1024, dim)
            self.token_embedding = nn.Embedding(vocab_size, dim, padding_idx=0)
            self.position_embedding = nn.Parameter(torch.randn(1, max_length, dim) * 0.02)
            block = nn.TransformerEncoderLayer(
                d_model=dim, nhead=4, dim_feedforward=dim * 4, dropout=0.1,
                activation='gelu', batch_first=True, norm_first=True)
            self.ids_transformer = nn.TransformerEncoder(block, num_layers=2, enable_nested_tensor=False)
            self.ids_norm = nn.LayerNorm(dim)
            self.ids_projection = nn.Linear(dim, dim)
            self.mlm_head = nn.Linear(dim, vocab_size)
            self.logit_scale = nn.Parameter(torch.tensor(math_module.log(1 / 0.07)))

        def image(self, pixels):
            return torch.nn.functional.normalize(self.image_projection(self.vision(pixels)), dim=-1)

        def ids_hidden(self, tokens):
            length = tokens.shape[1]
            padding = tokens.eq(0)
            values = self.token_embedding(tokens) + self.position_embedding[:, :length]
            return self.ids_norm(self.ids_transformer(values, src_key_padding_mask=padding))

        def ids(self, tokens):
            mask = tokens.ne(0).unsqueeze(-1)
            hidden = self.ids_hidden(tokens)
            pooled = (hidden * mask).sum(1) / mask.sum(1).clamp_min(1)
            return torch.nn.functional.normalize(self.ids_projection(pooled), dim=-1)

        def forward(self, pixels=None, tokens=None, mode='joint'):
            if mode == 'image':
                return self.image(pixels)
            if mode == 'ids':
                return self.ids(tokens)
            if mode == 'mlm':
                return self.mlm_head(self.ids_hidden(tokens))
            image_embeddings = self.image(pixels)
            ids_embeddings = self.ids(tokens)
            return image_embeddings, ids_embeddings

    return DualEncoder()


def _encode_candidates(model: Any, candidates: list[str], vocabulary: dict[str, int],
                       pad_id: int, max_length: int, device: Any) -> tuple[Any, dict[str, int]]:
    import torch

    model.eval()
    vectors = []
    with torch.no_grad():
        for start in range(0, len(candidates), 512):
            tokens = _token_tensor(candidates[start:start + 512], vocabulary, pad_id, max_length).to(device)
            vectors.append(model(None, tokens, mode='ids'))
    return torch.cat(vectors, dim=0), {sequence: i for i, sequence in enumerate(candidates)}


def _evaluate(model: Any, rows: list[dict[str, Any]], candidates: list[str], candidate_vectors: Any,
              candidate_index: dict[str, int], data_root: Path, image_size: int, batch_size: int, workers: int,
              train_ids: set[str], device: Any) -> dict[str, Any]:
    import torch
    from torch.utils.data import DataLoader
    from torchvision import transforms

    transform = transforms.Compose([transforms.Resize((image_size, image_size)), transforms.ToTensor(),
                                    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])])
    dataset = CropDataset(rows, data_root, transform)
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=False, num_workers=workers,
                        pin_memory=True, collate_fn=_collate_pairs)
    model.eval()
    with torch.no_grad():
        all_hits, ranks, coverages, seen_targets = [], [], [], []
        codepoint_hits: dict[str, list[int]] = defaultdict(list)
        for pixels, targets in loader:
            pixels = pixels.to(device, non_blocking=True)
            image_vectors = model(pixels, None, mode='image')
            logits = image_vectors @ candidate_vectors.T
            top_count = min(5, len(candidates))
            top_indices = logits.topk(top_count, dim=1).indices.cpu().tolist()
            for i, target_ids in enumerate(targets):
                target_indices = [candidate_index[ids] for ids in target_ids if ids in candidate_index]
                coverages.append(bool(target_indices))
                seen_targets.append(any(ids in train_ids for ids in target_ids))
                if not target_indices:
                    all_hits.append([0, 0])
                    ranks.append(float('inf'))
                    codepoint_hits[rows[len(all_hits) - 1]['codepoint']].append(0)
                    continue
                target_score = logits[i, target_indices].max()
                rank = int((logits[i] > target_score).sum().item()) + 1
                top_set = set(top_indices[i])
                hit1 = int(top_indices[i][0] in target_indices)
                hit5 = int(any(candidate in top_set for candidate in target_indices))
                all_hits.append([hit1, hit5])
                ranks.append(rank)
                codepoint_hits[rows[len(all_hits) - 1]['codepoint']].append(hit1)

    n = len(all_hits)
    macro_top1 = sum(sum(values) / len(values) for values in codepoint_hits.values()) / max(1, len(codepoint_hits))
    finite_ranks = [rank for rank in ranks if math.isfinite(rank)]
    return {
        'samples': n,
        'candidate_count': len(candidates),
        'target_coverage': sum(coverages) / max(1, n),
        'target_seen_in_training_fraction': sum(seen_targets) / max(1, n),
        'top1_hit': sum(pair[0] for pair in all_hits) / max(1, n),
        'top5_hit': sum(pair[1] for pair in all_hits) / max(1, n),
        'macro_codepoint_top1_hit': macro_top1,
        'mean_reciprocal_rank': sum(1 / rank for rank in finite_ranks) / max(1, n),
    }


def _multi_positive_loss(logits: Any, positives: Any):
    import torch
    positive_logits = logits.masked_fill(~positives, -torch.inf)
    image_loss = (torch.logsumexp(logits, dim=1) - torch.logsumexp(positive_logits, dim=1)).mean()
    valid_candidates = positives.any(dim=0)
    reverse_logits = logits[:, valid_candidates].T
    reverse_positives = positives[:, valid_candidates].T
    ids_loss = (torch.logsumexp(reverse_logits, dim=1) -
                torch.logsumexp(reverse_logits.masked_fill(~reverse_positives, -torch.inf), dim=1)).mean()
    return (image_loss + ids_loss) / 2


def smoke(args: argparse.Namespace) -> None:
    import torch
    from torchvision import transforms

    pair_dir, reference_dir = args.pairs.resolve(), args.references.resolve()
    pairs = read_jsonl(pair_dir / 'pairs.jsonl')
    references = read_jsonl(reference_dir / 'references.jsonl')
    splits = make_splits(pairs, references, args.seed)
    candidates = splits['all_candidate_ids']
    tokens_in_use = sorted({token for sequence in candidates for token in tokenize_ids(sequence)})
    vocabulary = {'[PAD]': 0, '[UNK]': 1, '[MASK]': 2,
                  **{token: i + 3 for i, token in enumerate(tokens_in_use)}}
    max_length = max(len(tokenize_ids(ids)) for ids in candidates)
    model = torch.nn.DataParallel(_build_model(len(vocabulary), max_length, args.embedding_dim).cuda(0),
                                  device_ids=[0, 1], output_device=0)
    transform = transforms.Compose([
        transforms.Resize((args.image_size, args.image_size)), transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    dataset = CropDataset(splits['train'][:4], pair_dir, transform)
    pixels, target_groups = _collate_pairs([dataset[i] for i in range(min(4, len(dataset)))])
    positives = sorted({ids for group in target_groups for ids in group})
    negative_pool = [ids for ids in splits['train_ids'] if ids not in set(positives)]
    negatives = random.sample(negative_pool, min(16, len(negative_pool)))
    candidate_ids = positives + negatives
    token_ids = _token_tensor(candidate_ids, vocabulary, 0, max_length).cuda(0)
    model.train()
    image_embeddings, ids_embeddings = model(pixels.cuda(0), token_ids)
    positive_sets = [set(group) for group in target_groups]
    mask = torch.tensor([[ids in group for ids in candidate_ids] for group in positive_sets],
                         dtype=torch.bool, device='cuda:0')
    loss = _multi_positive_loss(image_embeddings @ ids_embeddings.T, mask)
    loss.backward()
    if any(not torch.isfinite(parameter.grad).all() for parameter in model.parameters()
           if parameter.grad is not None):
        raise RuntimeError('Non-finite gradient during two-GPU smoke step')
    print('IDS_SMOKE_OK '+json.dumps({
        'loss': float(loss.detach()), 'image_shape': list(image_embeddings.shape),
        'ids_shape': list(ids_embeddings.shape),
        'gpu0': torch.cuda.get_device_name(0), 'gpu1': torch.cuda.get_device_name(1),
        'gpu0_peak_mb': round(torch.cuda.max_memory_allocated(0) / 1048576, 1),
        'gpu1_peak_mb': round(torch.cuda.max_memory_allocated(1) / 1048576, 1),
    }), flush=True)


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + '\n',
                    encoding='utf-8')


def run(args: argparse.Namespace) -> None:
    import numpy as np
    import torch
    from torch.utils.data import DataLoader, TensorDataset, WeightedRandomSampler
    from torchvision import transforms

    if torch.cuda.device_count() < 2:
        raise RuntimeError(f'Two visible CUDA devices are required; got {torch.cuda.device_count()}')
    if args.run_dir.exists():
        raise ValueError(f'Run directory already exists: {args.run_dir}')
    args.run_dir.mkdir(parents=True)
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    torch.cuda.manual_seed_all(args.seed)
    torch.set_num_threads(4)

    pair_dir, reference_dir = args.pairs.resolve(), args.references.resolve()
    pair_manifest_path = pair_dir / 'manifest.json'
    reference_manifest_path = reference_dir / 'manifest.json'
    pairs_path, references_path = pair_dir / 'pairs.jsonl', reference_dir / 'references.jsonl'
    pair_manifest, reference_manifest = json.loads(pair_manifest_path.read_text()), json.loads(reference_manifest_path.read_text())
    if pair_manifest.get('schema') != 'guji-image-ids-scan-pairs/1':
        raise ValueError('Unexpected weak-pair dataset schema')
    if pair_manifest.get('sources', {}).get('ids_references_sha256') != sha256(references_path):
        raise ValueError('The IDS references differ from the weak-pair manifest')
    if reference_manifest.get('schema') != 'guji-image-ids-reference/1':
        raise ValueError('Unexpected IDS reference dataset schema')
    rows, references = read_jsonl(pairs_path), read_jsonl(references_path)
    if args.verify_images:
        for row in rows:
            image_path = pair_dir / row['image']
            if sha256(image_path) != row['image_sha256']:
                raise ValueError(f"Crop changed: {row['sample_id']}")
    splits = make_splits(rows, references, args.seed)
    all_candidates = splits['all_candidate_ids']
    vocab_tokens = sorted({token for sequence in all_candidates for token in tokenize_ids(sequence)})
    special = {'[PAD]': 0, '[UNK]': 1, '[MASK]': 2}
    vocabulary = {**special, **{token: i + len(special) for i, token in enumerate(vocab_tokens)}}
    pad_id, mask_id, max_length = 0, 2, max(len(tokenize_ids(ids)) for ids in all_candidates)
    train_ids = set(splits['train_ids'])
    split_info = {**splits['info'], 'train_rows': len(splits['train']),
                  'heldout_page_rows': len(splits['page_eval']), 'heldout_codepoint_rows': len(splits['codepoint_eval'])}
    _write_json(args.run_dir / 'split.json', split_info)
    (args.run_dir / 'vocabulary.json').write_text(json.dumps(vocabulary, ensure_ascii=False, sort_keys=True), encoding='utf-8')

    model = _build_model(len(vocabulary), max_length, args.embedding_dim).cuda(0)
    model = torch.nn.DataParallel(model, device_ids=[0, 1], output_device=0)
    device = torch.device('cuda:0')
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)

    token_rows = [_token_tensor([sequence], vocabulary, pad_id, max_length)[0] for sequence in all_candidates]
    sequence_matrix = torch.nn.utils.rnn.pad_sequence(token_rows, batch_first=True, padding_value=pad_id)
    mlm_loader = DataLoader(TensorDataset(sequence_matrix), batch_size=args.mlm_batch_size,
                            shuffle=True, num_workers=0, pin_memory=True)
    mlm_optimizer = torch.optim.AdamW(
        list(model.module.token_embedding.parameters()) + list(model.module.ids_transformer.parameters()) +
        list(model.module.ids_norm.parameters()) + list(model.module.mlm_head.parameters()) +
        [model.module.position_embedding], lr=args.mlm_lr, weight_decay=args.weight_decay)
    mlm_started = time.time()
    for epoch in range(args.mlm_epochs):
        model.train()
        total_loss, steps = 0.0, 0
        for (tokens,) in mlm_loader:
            tokens = tokens.to(device, non_blocking=True)
            mask = (torch.rand(tokens.shape, device=device) < 0.15) & tokens.ne(pad_id)
            if not mask.any():
                continue
            masked_tokens = tokens.clone()
            masked_tokens[mask] = mask_id
            logits = model(None, masked_tokens, mode='mlm')
            loss = torch.nn.functional.cross_entropy(logits[mask], tokens[mask])
            mlm_optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            mlm_optimizer.step()
            total_loss += float(loss.detach())
            steps += 1
        print('IDS_MLM '+json.dumps({'epoch': epoch + 1, 'mean_loss': total_loss / max(1, steps),
                                     'steps': steps, 'elapsed_s': round(time.time() - mlm_started, 2)}), flush=True)

    train_counts = Counter(row['codepoint'] for row in splits['train'])
    sample_weights = [1 / math.sqrt(train_counts[row['codepoint']]) for row in splits['train']]
    sampler = WeightedRandomSampler(sample_weights, num_samples=len(sample_weights), replacement=False)
    fill = (220, 190, 157)
    train_transform = transforms.Compose([
        transforms.Resize((args.image_size, args.image_size)),
        transforms.RandomAffine(degrees=2, translate=(0.04, 0.04), scale=(0.88, 1.12), fill=fill),
        transforms.ColorJitter(brightness=0.18, contrast=0.18, saturation=0.08),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    train_dataset = CropDataset(splits['train'], pair_dir, train_transform)
    loader = DataLoader(train_dataset, batch_size=args.batch_size, sampler=sampler,
                        num_workers=args.workers, pin_memory=True, collate_fn=_collate_pairs,
                        persistent_workers=args.workers > 0)
    negative_pool = splits['train_ids']
    config = {
        'schema': SCHEMA, 'seed': args.seed, 'epochs': args.epochs,
        'batch_size_global': args.batch_size, 'negative_candidates_per_batch': args.negatives,
        'image_size': args.image_size, 'embedding_dim': args.embedding_dim,
        'visual_encoder': 'torchvision DenseNet121 ImageNet-1K pretrained',
        'ids_encoder': '2-layer 4-head Transformer, Unicode-token IDS strings, MLM on all reference trees',
        'mlm_epochs': args.mlm_epochs, 'training_objective': 'symmetric multi-positive contrastive retrieval',
        'weak_label_caveat': 'No crop or IDS reference was manually verified; metrics measure agreement with weak labels.',
        'input_hashes': {
            'pair_manifest': sha256(pair_manifest_path), 'pairs_jsonl': sha256(pairs_path),
            'reference_manifest': sha256(reference_manifest_path), 'references_jsonl': sha256(references_path),
            'trainer': sha256(Path(__file__)),
        },
        'split': split_info,
        'runtime': {'python': os.sys.version.split()[0], 'torch': torch.__version__,
                    'cuda': torch.version.cuda, 'torchvision': __import__('torchvision').__version__,
                    'gpus': [{'name': torch.cuda.get_device_name(i), 'capability': torch.cuda.get_device_capability(i)}
                             for i in (0, 1)]},
    }
    _write_json(args.run_dir / 'provenance.json', config)
    metrics_path = args.run_dir / 'metrics.jsonl'
    best_score, best_epoch, best_metrics = -1.0, 0, None

    def evaluate_epoch(epoch: int) -> None:
        nonlocal best_score, best_epoch, best_metrics
        all_vectors, all_index = _encode_candidates(model, all_candidates, vocabulary, pad_id, max_length, device)
        page = _evaluate(model, splits['page_eval'], all_candidates, all_vectors, all_index,
                         pair_dir, args.image_size, args.eval_batch_size,
                         args.workers, train_ids, device)
        codepoint = _evaluate(model, splits['codepoint_eval'], all_candidates, all_vectors, all_index,
                              pair_dir, args.image_size, args.eval_batch_size,
                              args.workers, train_ids, device)
        del all_vectors, all_index
        component_candidates = splits['component_candidate_ids']
        component_vectors, component_index = _encode_candidates(
            model, component_candidates, vocabulary, pad_id, max_length, device)
        component = _evaluate(model, splits['codepoint_eval'], component_candidates, component_vectors,
                              component_index, pair_dir, args.image_size, args.eval_batch_size,
                              args.workers, train_ids, device)
        score = (page['top1_hit'] + codepoint['top1_hit']) / 2
        record = {'epoch': epoch, 'selection_score': score, 'page_holdout': page,
                  'codepoint_holdout_full_library': codepoint,
                  'codepoint_holdout_component_known_library': component}
        with metrics_path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + '\n')
        print('IDS_EVAL '+json.dumps(record, ensure_ascii=False, sort_keys=True), flush=True)
        if score > best_score:
            best_score, best_epoch, best_metrics = score, epoch, record
            checkpoint = {'state_dict': model.module.state_dict(), 'epoch': epoch,
                          'metrics': record, 'vocabulary': vocabulary,
                          'config': {k: v for k, v in config.items() if k != 'runtime'}}
            torch.save(checkpoint, args.run_dir / 'best.pt')

    if args.evaluate_initial:
        evaluate_epoch(0)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs, eta_min=args.lr * 0.05)
    started = time.time()
    for epoch in range(args.epochs):
        model.train()
        total_loss, steps = 0.0, 0
        for step, (pixels, targets) in enumerate(loader, start=1):
            pixels = pixels.to(device, non_blocking=True)
            positive_ids = sorted({ids for group in targets for ids in group})
            positive_set = [set(group) for group in targets]
            positive_union = set(positive_ids)
            negative_count = min(args.negatives, len(negative_pool))
            negative_pool_available = [ids for ids in negative_pool if ids not in positive_union]
            if negative_count and negative_pool_available:
                negatives = random.sample(negative_pool_available, min(negative_count, len(negative_pool_available)))
            else:
                negatives = []
            candidate_ids = positive_ids + negatives
            tokens = _token_tensor(candidate_ids, vocabulary, pad_id, max_length).to(device)
            image_vectors, ids_vectors = model(pixels, tokens)
            positive_mask = torch.tensor([[ids in group for ids in candidate_ids] for group in positive_set],
                                         dtype=torch.bool, device=device)
            logits = image_vectors @ ids_vectors.T * model.module.logit_scale.exp().clamp(max=100)
            loss = _multi_positive_loss(logits, positive_mask)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            with torch.no_grad():
                model.module.logit_scale.clamp_(max=math.log(100))
            total_loss += float(loss.detach())
            steps += 1
            if step % 50 == 0 or step == len(loader):
                print('IDS_TRAIN '+json.dumps({'epoch': epoch + 1, 'step': step, 'steps': len(loader),
                                               'mean_loss': total_loss / steps,
                                               'elapsed_s': round(time.time() - started, 2),
                                               'gpu0_peak_mb': round(torch.cuda.max_memory_allocated(0) / 1048576, 1),
                                               'gpu1_peak_mb': round(torch.cuda.max_memory_allocated(1) / 1048576, 1)}),
                      flush=True)
        scheduler.step()
        epoch_record = {'epoch': epoch + 1, 'mean_loss': total_loss / max(1, steps),
                        'learning_rate': scheduler.get_last_lr()[0],
                        'elapsed_s': round(time.time() - started, 2)}
        _write_json(args.run_dir / f'epoch-{epoch + 1:02d}.json', epoch_record)
        if (epoch + 1) % args.eval_every == 0 or epoch + 1 == args.epochs:
            evaluate_epoch(epoch + 1)

    if best_metrics is None:
        raise RuntimeError('No evaluation checkpoint was selected')
    _write_json(args.run_dir / 'selected.json', {'status': 'complete', 'selected_epoch': best_epoch,
                                                 'selection_score': best_score, 'metrics': best_metrics,
                                                 'test_used_for_selection': False})
    print('IDS_TRAIN_COMPLETE '+json.dumps({'run_dir': str(args.run_dir), 'selected_epoch': best_epoch,
                                            'selection_score': best_score,
                                            'elapsed_s': round(time.time() - started, 2)}), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pairs', type=Path, required=True)
    parser.add_argument('--references', type=Path, required=True)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--seed', type=int, default=20261128)
    parser.add_argument('--epochs', type=int, default=20)
    parser.add_argument('--batch-size', type=int, default=64)
    parser.add_argument('--negatives', type=int, default=256)
    parser.add_argument('--mlm-epochs', type=int, default=1)
    parser.add_argument('--mlm-batch-size', type=int, default=128)
    parser.add_argument('--image-size', type=int, default=128)
    parser.add_argument('--embedding-dim', type=int, default=256)
    parser.add_argument('--eval-every', type=int, default=5)
    parser.add_argument('--eval-batch-size', type=int, default=64)
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--lr', type=float, default=2e-4)
    parser.add_argument('--mlm-lr', type=float, default=3e-4)
    parser.add_argument('--weight-decay', type=float, default=1e-4)
    parser.add_argument('--verify-images', action='store_true')
    parser.add_argument('--evaluate-initial', action='store_true')
    parser.add_argument('--smoke', action='store_true')
    args = parser.parse_args()
    smoke(args) if args.smoke else run(args)


if __name__ == '__main__':
    main()
