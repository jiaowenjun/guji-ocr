#!/usr/bin/env python3
"""Font glyph -> prefix IDS generation, with frozen splits and constrained beam search."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import random
import shutil
import time
import unicodedata

import torch
from torch import nn
from torch.nn import functional as F
from torch.utils.data import Dataset, DataLoader
from torchvision import models, transforms
from torchvision.models.feature_extraction import create_feature_extractor
from torchvision.transforms import functional as TF
from PIL import Image

SCHEMA = 'guji-font-ids-generation/1'
IDC_ARITY = {ch: (3 if ch in '⿲⿳' else 2) for ch in '⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻'}
PAD, BOS, EOS, UNK = 0, 1, 2, 3


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def read_jsonl(path):
    with Path(path).open(encoding='utf-8') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def parse_tree(sequence):
    """Parse one resolved classical IDS tree, including a single leaf."""
    def visit(index):
        if index >= len(sequence):
            raise ValueError('Unclosed IDS')
        ch = sequence[index]
        if ch in '[]&;' or (0x2FF0 <= ord(ch) <= 0x2FFF and ch not in IDC_ARITY):
            raise ValueError('Unresolved or unsupported IDS token')
        children, index = [], index + 1
        for _ in range(IDC_ARITY.get(ch, 0)):
            child, index = visit(index)
            children.append(child)
        return (ch, children), index
    tree, end = visit(0)
    if end != len(sequence):
        raise ValueError('More than one tree')
    return tree


def valid_ids(sequence):
    try:
        parse_tree(sequence)
        return True
    except ValueError:
        return False


def edit_distance(a, b):
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1,
                               previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def tree_edit_distance(left, right):
    """Zhang-Shasha ordered tree edit distance; unit insert/delete/relabel costs."""
    def postorder(tree):
        labels, lmd = [''], [0]
        def visit(node):
            first = None
            for child in node[1]:
                child_first = visit(child)
                if first is None:
                    first = child_first
            labels.append(node[0])
            first = len(labels) - 1 if first is None else first
            lmd.append(first)
            return first
        visit(tree)
        keyroots = sorted({value: i for i, value in enumerate(lmd) if i}.values())
        return labels, lmd, keyroots
    a, al, ak = postorder(parse_tree(left))
    b, bl, bk = postorder(parse_tree(right))
    distance = [[0] * len(b) for _ in a]
    for i in ak:
        for j in bk:
            ai, bj = al[i], bl[j]
            forest = [[0] * (j - bj + 2) for _ in range(i - ai + 2)]
            for x in range(1, len(forest)):
                forest[x][0] = x
            for y in range(1, len(forest[0])):
                forest[0][y] = y
            for x in range(ai, i + 1):
                for y in range(bj, j + 1):
                    fx, fy = x - ai + 1, y - bj + 1
                    if al[x] == ai and bl[y] == bj:
                        replace = forest[fx - 1][fy - 1] + (a[x] != b[y])
                        forest[fx][fy] = min(forest[fx - 1][fy] + 1,
                                             forest[fx][fy - 1] + 1, replace)
                        distance[x][y] = forest[fx][fy]
                    else:
                        forest[fx][fy] = min(forest[fx - 1][fy] + 1, forest[fx][fy - 1] + 1,
                                             forest[al[x] - ai][bl[y] - bj] + distance[x][y])
    return distance[-1][-1]


def load_data(root, verify_images=False, audit_test=False):
    root = Path(root)
    manifest = json.loads((root / 'manifest.json').read_text())
    if manifest['schema'] != 'guji-image-ids-font-pairs/1':
        raise ValueError('Expected frozen font dataset')
    if digest(root / 'vocabulary.json') != manifest['vocabulary_sha256']:
        raise ValueError('Vocabulary hash mismatch')
    vocabulary = json.loads((root / 'vocabulary.json').read_text())['tokens']
    if [vocabulary[x] for x in ('[PAD]', '[BOS]', '[EOS]', '[UNK]')] != [PAD, BOS, EOS, UNK]:
        raise ValueError('Unexpected special tokens')
    if sorted(vocabulary.values()) != list(range(len(vocabulary))):
        raise ValueError('Non-contiguous vocabulary')
    splits = {}
    owners = defaultdict(dict)
    for split in ('train', 'validation', 'test') if audit_test else ('train', 'validation'):
        name = split + '.jsonl'
        if digest(root / name) != manifest['tables'][name]['sha256']:
            raise ValueError(f'Frozen table changed: {name}')
        rows = read_jsonl(root / name)
        if len(rows) != manifest['tables'][name]['rows']:
            raise ValueError(f'Row count mismatch: {name}')
        for row in rows:
            if row['split'] != split or row['font_plane'] not in ('0', '2'):
                raise ValueError('Wrong split/domain or plane F in supervision')
            if not row['target_ids'] or any(not valid_ids(s) for s in row['target_ids']):
                raise ValueError('Invalid supervision')
            identities = {
                'sample': [row['sample_id']], 'group': [row['split_group']],
                'raster': [row['raster_sha256']], 'ids': row['target_ids'],
                'alias': [unicodedata.normalize('NFKC', chr(int(row['codepoint'][2:], 16)))],
            }
            for kind, values in identities.items():
                for value in values:
                    if owners[kind].setdefault(value, split) != split:
                        raise ValueError(f'Cross-split {kind} leakage')
            image_path = root / row['image']
            if not image_path.resolve().is_relative_to(root.resolve()) or not image_path.is_file():
                raise ValueError(f'Invalid image path: {image_path}')
            if verify_images:
                if digest(image_path) != row['image_sha256']:
                    raise ValueError(f'Image hash mismatch: {image_path}')
                with Image.open(image_path) as image:
                    if image.size != (128, 128) or image.mode != 'L' or image.getextrema()[0] == 255:
                        raise ValueError(f'Invalid image: {image_path}')
        splits[split] = rows
    observed = {token for row in splits['train'] for s in row['target_ids'] for token in s}
    expected = set(vocabulary) - {'[PAD]', '[BOS]', '[EOS]', '[UNK]'}
    if observed | set(IDC_ARITY) != expected:
        raise ValueError('Vocabulary must come from training labels only')
    identity = {'manifest_sha256': digest(root / 'manifest.json'),
                'vocabulary_sha256': manifest['vocabulary_sha256'],
                'table_hashes': {s: manifest['tables'][s + '.jsonl']['sha256'] for s in splits},
                'samples': {s: len(rows) for s, rows in splits.items()},
                'vocabulary_size': len(vocabulary), 'image_hashes_verified': verify_images}
    return splits, vocabulary, identity


class FontDataset(Dataset):
    def __init__(self, root, rows, vocabulary, seed, augment=False):
        self.root, self.rows, self.vocabulary = Path(root), rows, vocabulary
        self.seed, self.augment, self.epoch = seed, augment, 0
        self.normalize = transforms.Normalize([.485, .456, .406], [.229, .224, .225])

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]
        rng = random.Random(self.seed + self.epoch * 1000003 + index)
        reference = rng.choice(row['target_ids']) if row['target_ids'] else ''
        with Image.open(self.root / row['image']) as source:
            image = source.convert('RGB')
        if self.augment:
            image = TF.affine(image, angle=0, translate=[rng.randint(-3, 3), rng.randint(-3, 3)],
                              scale=rng.uniform(.95, 1.05), shear=0,
                              interpolation=transforms.InterpolationMode.BILINEAR, fill=255)
        tokens = [BOS] + [self.vocabulary.get(t, UNK) for t in reference] + [EOS]
        return self.normalize(TF.to_tensor(image)), tokens, index


def collate(batch):
    pixels, sequences, indices = zip(*batch)
    tokens = torch.full((len(batch), max(map(len, sequences))), PAD, dtype=torch.long)
    for i, sequence in enumerate(sequences):
        tokens[i, :len(sequence)] = torch.tensor(sequence)
    return torch.stack(pixels), tokens, list(indices)


def position_2d(height, width, dim, device):
    frequency = 10000 ** (-torch.arange(dim // 4, device=device).float() / (dim // 4))
    y, x = torch.meshgrid(torch.arange(height, device=device).float() * (16 / height),
                          torch.arange(width, device=device).float() * (16 / width), indexing='ij')
    y, x = y.flatten()[:, None] * frequency, x.flatten()[:, None] * frequency
    return torch.cat((y.sin(), y.cos(), x.sin(), x.cos()), dim=-1).unsqueeze(0)


class IDSGenerator(nn.Module):
    def __init__(self, backbone, vocabulary_size, dim=256, layers=4, heads=4,
                 max_tokens=32, pretrained=True, head_seed=20261128):
        super().__init__()
        if backbone == 'resnet34':
            base = models.resnet34(weights=models.ResNet34_Weights.IMAGENET1K_V1 if pretrained else None)
            nodes, channels = {'layer2': 's8', 'layer3': 's16', 'layer4': 's32'}, [128, 256, 512]
        elif backbone == 'densenet121':
            base = models.densenet121(weights=models.DenseNet121_Weights.IMAGENET1K_V1 if pretrained else None)
            nodes = {'features.transition2.relu': 's8', 'features.transition3.relu': 's16',
                     'features.norm5': 's32'}
            channels = [512, 1024, 1024]
        else:
            raise ValueError(backbone)
        self.encoder = create_feature_extractor(base, return_nodes=nodes)
        # Common decoder initialization, independent of the backbone's parameter count.
        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(head_seed)
            self.projections = nn.ModuleList([nn.Conv2d(c, dim, 1) for c in channels])
            torch.manual_seed(head_seed)
            self.memory_norm = nn.LayerNorm(dim)
            self.scale_embedding = nn.Parameter(torch.randn(2, dim) * .02)
            self.embedding = nn.Embedding(vocabulary_size, dim, padding_idx=PAD)
            self.target_position = nn.Parameter(torch.randn(1, max_tokens + 1, dim) * .02)
            layer = nn.TransformerDecoderLayer(dim, heads, dim * 4, dropout=.1,
                                               activation='gelu', batch_first=True, norm_first=True)
            self.decoder = nn.TransformerDecoder(layer, layers, norm=nn.LayerNorm(dim))
            self.output = nn.Linear(dim, vocabulary_size)
        self.max_tokens = max_tokens

    def encode(self, pixels):
        features = self.encoder(pixels)
        maps = [projection(F.relu(features[key])) for projection, key in
                zip(self.projections, ('s8', 's16', 's32'))]
        # Preserve the full backbone: deepest features feed the two spatial scales top-down.
        maps[1] = maps[1] + F.interpolate(maps[2], size=maps[1].shape[-2:], mode='bilinear', align_corners=False)
        maps[0] = maps[0] + F.interpolate(maps[1], size=maps[0].shape[-2:], mode='bilinear', align_corners=False)
        memories = []
        for scale, feature in enumerate(maps[:2]):
            b, c, h, w = feature.shape
            spatial = feature.flatten(2).transpose(1, 2)
            memories.append(self.memory_norm(spatial) + position_2d(h, w, c, feature.device)
                            + self.scale_embedding[scale])
        return torch.cat(memories, dim=1)

    def decode(self, memory, tokens, last_only=False):
        length = tokens.shape[1]
        if length > self.max_tokens:
            raise ValueError('Decoder context exceeds configured length')
        target = self.embedding(tokens) + self.target_position[:, :length]
        causal = torch.ones(length, length, device=tokens.device, dtype=torch.bool).triu(1)
        hidden = self.decoder(target, memory, tgt_mask=causal, tgt_key_padding_mask=tokens.eq(PAD))
        return self.output(hidden[:, -1] if last_only else hidden)

    def forward(self, pixels, tokens):
        return self.decode(self.encode(pixels), tokens)


def grammar_mask(pending, arities, remaining_after):
    """A candidate must leave space for all remaining leaves plus EOS."""
    after = pending[:, None] - 1 + arities[None, :]
    allowed = (pending[:, None] > 0) & (after >= 0) & (after + 1 <= remaining_after)
    allowed[:, :4] = False
    allowed[:, EOS] = pending.eq(0)
    return allowed


@torch.inference_mode()
def beam_decode(model, memory, vocabulary, beam_size=5, length_penalty=.6):
    device, batch, vocab_size = memory.device, memory.shape[0], len(vocabulary)
    inverse = {v: k for k, v in vocabulary.items()}
    arities = torch.zeros(vocab_size, dtype=torch.long, device=device)
    for token, arity in IDC_ARITY.items():
        arities[vocabulary[token]] = arity
    sequences = torch.full((batch, beam_size, 1), BOS, device=device, dtype=torch.long)
    scores = torch.full((batch, beam_size), -torch.inf, device=device)
    scores[:, 0] = 0
    pending = torch.ones(batch, beam_size, device=device, dtype=torch.long)
    finished = torch.zeros(batch, beam_size, device=device, dtype=torch.bool)
    lengths = torch.zeros_like(pending)
    expanded = memory[:, None].expand(-1, beam_size, -1, -1).reshape(batch * beam_size, *memory.shape[1:])
    for step in range(model.max_tokens):
        logits = model.decode(expanded, sequences.flatten(0, 1), last_only=True)
        logprob = logits.log_softmax(-1)
        allowed = grammar_mask(pending.flatten(), arities, model.max_tokens - step - 1)
        logprob.masked_fill_(~allowed, -torch.inf)
        done = finished.flatten()
        logprob[done] = -torch.inf
        logprob[done, EOS] = 0
        candidate_scores = scores[:, :, None] + logprob.reshape(batch, beam_size, vocab_size)
        candidate_lengths = lengths + (~finished).long()
        rank = candidate_scores / (((5 + candidate_lengths[:, :, None]) / 6) ** length_penalty)
        _, selection = rank.flatten(1).topk(beam_size, dim=-1)
        parent, token = selection // vocab_size, selection % vocab_size
        scores = candidate_scores.flatten(1).gather(1, selection)
        lengths = candidate_lengths.gather(1, parent)
        sequences = torch.cat((sequences.gather(1, parent[:, :, None].expand(-1, -1, sequences.shape[-1])),
                               token[:, :, None]), dim=-1)
        old_finished = finished.gather(1, parent)
        pending = pending.gather(1, parent) + torch.where(
            old_finished | token.eq(EOS), 0, arities[token] - 1)
        finished = old_finished | token.eq(EOS)
        if finished.all():
            break
    result = []
    seq_cpu, score_cpu, len_cpu = sequences.cpu().tolist(), scores.cpu().tolist(), lengths.cpu().tolist()
    for paths, raw_scores, sizes in zip(seq_cpu, score_cpu, len_cpu):
        candidates, seen = [], set()
        for path, score, size in zip(paths, raw_scores, sizes):
            tail = path[1:]
            if EOS not in tail or not math.isfinite(score):
                continue
            ids = ''.join(inverse[t] for t in tail[:tail.index(EOS)])
            if ids in seen or not valid_ids(ids):
                continue
            seen.add(ids)
            candidates.append({'ids': ids, 'log_probability': score,
                               'rank_score': score / (((5 + size) / 6) ** length_penalty)})
        result.append(sorted(candidates, key=lambda r: r['rank_score'], reverse=True))
    return result


@torch.inference_mode()
def raw_greedy(model, memory, vocabulary):
    inverse = {v: k for k, v in vocabulary.items()}
    tokens = torch.full((len(memory), 1), BOS, dtype=torch.long, device=memory.device)
    done = torch.zeros(len(memory), dtype=torch.bool, device=memory.device)
    for _ in range(model.max_tokens):
        token = model.decode(memory, tokens, last_only=True).argmax(-1)
        token = torch.where(done, EOS, token)
        tokens = torch.cat((tokens, token[:, None]), dim=1)
        done |= token.eq(EOS)
        if done.all():
            break
    result = []
    for path in tokens.cpu().tolist():
        tail = path[1:]
        ended = EOS in tail
        sequence = ''.join(inverse[t] for t in tail[:tail.index(EOS)] if t != EOS) if ended else ''.join(inverse[t] for t in tail)
        result.append({'ids': sequence, 'ended': ended, 'valid': ended and valid_ids(sequence)})
    return result


def per_glyph_loss(logits, targets):
    losses = F.cross_entropy(logits.transpose(1, 2), targets, ignore_index=PAD, reduction='none')
    return (losses.sum(1) / targets.ne(PAD).sum(1).clamp_min(1)).mean()


def sample_metrics(row, candidates, raw, vocabulary):
    refs = row['target_ids']
    predictions = [item['ids'] for item in candidates]
    first = predictions[0] if predictions else ''
    known = any(all(t in vocabulary for t in ref) for ref in refs)
    def normalized(a, b):
        return edit_distance(a, b) / max(len(a), len(b), 1)
    return {
        'top1': float(first in refs), 'top5': float(bool(set(predictions[:5]) & set(refs))),
        'known': known, 'valid': float(bool(first) and valid_ids(first)),
        'raw_valid': float(raw['valid']),
        'token_edit': min(normalized(first, ref) for ref in refs),
        'operator_edit': min(normalized([t for t in first if t in IDC_ARITY],
                                       [t for t in ref if t in IDC_ARITY]) for ref in refs),
        'leaf_edit': min(normalized([t for t in first if t not in IDC_ARITY],
                                   [t for t in ref if t not in IDC_ARITY]) for ref in refs),
        'tree_edit': min(tree_edit_distance(first, ref) / (len(first) + len(ref)) for ref in refs)
                     if first and valid_ids(first) else 1.,
    }


class MetricAccumulator:
    def __init__(self):
        self.groups = defaultdict(Counter)

    def add(self, keys, values):
        for key in keys:
            self.groups[key]['count'] += 1
            self.groups[key].update({k: v for k, v in values.items() if k != 'known'})

    def summary(self):
        return {key: {'samples': int(values['count']), **{k: v / values['count'] for k, v in values.items()
                                                        if k != 'count'}}
                for key, values in sorted(self.groups.items())}


@torch.inference_mode()
def evaluate(model, loader, rows, vocabulary, leaf_frequencies, beam_size=5, prediction_path=None):
    model.eval()
    metrics = MetricAccumulator()
    device = next(model.parameters()).device
    stream = Path(prediction_path).open('w', encoding='utf-8') if prediction_path else None
    started = time.monotonic()
    try:
        for batch_index, (pixels, _, indices) in enumerate(loader):
            memory = model.encode(pixels.to(device, non_blocking=True))
            candidates = beam_decode(model, memory, vocabulary, beam_size)
            raw = raw_greedy(model, memory, vocabulary)
            for index, prediction, greedy in zip(indices, candidates, raw):
                row = rows[index]
                result = sample_metrics(row, prediction, greedy, vocabulary)
                ref = row['ids_references'][0]
                min_frequency = min((leaf_frequencies[t] for t in ref['leaf_tokens']), default=0)
                frequency_group = '0' if min_frequency == 0 else '1-5' if min_frequency <= 5 else '6+'
                keys = ['all', 'known_leaves' if result['known'] else 'unseen_leaves',
                        f'plane:{row["font_plane"]}', f'coverage:{row["component_coverage"]}',
                        f'idc:{ref["ids"][0]}', f'depth:{ref["depth"]}',
                        f'leaves:{len([t for t in ref["ids"] if t not in IDC_ARITY])}',
                        f'multi_reference:{len(row["target_ids"]) > 1}', f'leaf_frequency:{frequency_group}']
                metrics.add(keys, result)
                if stream:
                    stream.write(json.dumps({'sample_id': row['sample_id'], 'codepoint': row['codepoint'],
                                             'image': row['image'], 'references': row['target_ids'],
                                             'candidates': prediction, 'raw_greedy': greedy,
                                             'metrics': result}, ensure_ascii=False) + '\n')
            if batch_index % 25 == 0:
                print(json.dumps({'event': 'evaluation_progress', 'batches': batch_index + 1,
                                  'total_batches': len(loader)}, ensure_ascii=False), flush=True)
    finally:
        if stream:
            stream.close()
    return {'groups': metrics.summary(), 'seconds': time.monotonic() - started}


def make_loader(dataset, batch_size, workers, shuffle, seed):
    generator = torch.Generator().manual_seed(seed)
    return DataLoader(dataset, batch_size=batch_size, shuffle=shuffle, num_workers=workers,
                      collate_fn=collate, pin_memory=torch.cuda.is_available(), generator=generator,
                      persistent_workers=False)


def save_checkpoint(path, state):
    temporary = Path(str(path) + '.tmp')
    torch.save(state, temporary)
    temporary.replace(path)


def model_from_config(config, vocabulary_size, pretrained):
    return IDSGenerator(config['backbone'], vocabulary_size, config['dim'], config['layers'],
                        config['heads'], config['max_tokens'], pretrained, config['seed'])


def train(args):
    if args.resume:
        if not args.run_dir.is_dir() or args.resume.resolve().parent != args.run_dir.resolve():
            raise ValueError('Resume checkpoint must belong to the existing run directory')
    else:
        args.run_dir.mkdir(parents=True, exist_ok=False)
    config = {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()}
    write_json(args.run_dir / 'status.json', {'state': 'initializing', 'backbone': args.backbone})
    splits, vocabulary, identity = load_data(args.data, args.verify_images)
    full_train = splits['train']
    frequencies = Counter(t for row in full_train for t in set(row['leaf_tokens']))
    train_rows, validation_rows = full_train, splits['validation']
    if args.overfit_samples:
        indices = random.Random(args.seed).sample(range(len(full_train)), args.overfit_samples)
        train_rows = [full_train[i] for i in indices]
        validation_rows = train_rows
        config['evaluation_scope'] = 'smoke: training subset only; not held-out performance'
    else:
        config['evaluation_scope'] = 'frozen validation; test not loaded'
    maximum = max(len(s) + 1 for row in train_rows for s in row['target_ids'])
    if maximum > args.max_tokens:
        raise ValueError(f'Training sequence would truncate: requires {maximum} output tokens')
    torch.manual_seed(args.seed)
    random.seed(args.seed)
    torch.set_num_threads(args.threads)
    device = torch.device(args.device)
    if device.type == 'cuda':
        torch.backends.cudnn.benchmark = True
    model = model_from_config(config, len(vocabulary), not args.no_pretrained and not args.resume).to(device)
    encoder_ids = {id(p) for p in model.encoder.parameters()}
    optimizer = torch.optim.AdamW([
        {'params': model.encoder.parameters(), 'lr': args.encoder_lr},
        {'params': [p for p in model.parameters() if id(p) not in encoder_ids], 'lr': args.decoder_lr},
    ], weight_decay=args.weight_decay)
    dataset = FontDataset(args.data, train_rows, vocabulary, args.seed, augment=not args.overfit_samples)
    validation = FontDataset(args.data, validation_rows, vocabulary, args.seed)
    validation_loader = make_loader(validation, args.eval_batch_size, args.workers, False, args.seed)
    steps_per_epoch = math.ceil(len(dataset) / args.batch_size)
    total_steps, warmup_steps = steps_per_epoch * args.epochs, steps_per_epoch * args.warmup_epochs
    def multiplier(step):
        if step < warmup_steps:
            return (step + 1) / max(1, warmup_steps)
        fraction = (step - warmup_steps) / max(1, total_steps - warmup_steps)
        return .1 + .9 * (1 + math.cos(math.pi * min(1., fraction))) / 2
    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, multiplier)
    best, stale, start_epoch, global_step = (-1., -float('inf')), 0, 1, 0
    elapsed_before = 0.
    if args.resume:
        state = torch.load(args.resume, map_location='cpu', weights_only=False)
        if state['dataset_identity'] != identity or state['vocabulary'] != vocabulary:
            raise ValueError('Resume data identity mismatch')
        for key in ('backbone', 'dim', 'layers', 'heads', 'max_tokens', 'batch_size', 'epochs',
                    'seed', 'encoder_lr', 'decoder_lr', 'weight_decay', 'warmup_epochs', 'overfit_samples'):
            if state['config'][key] != config[key]:
                raise ValueError(f'Resume configuration mismatch: {key}')
        model.load_state_dict(state['model'])
        optimizer.load_state_dict(state['optimizer'])
        scheduler.load_state_dict(state['scheduler'])
        best, stale = tuple(state['best']), state['stale']
        start_epoch, global_step = state['epoch'] + 1, state['global_step']
        elapsed_before = state['elapsed_seconds']
        torch.set_rng_state(state['torch_rng'])
        if device.type == 'cuda':
            torch.cuda.set_rng_state_all(state['cuda_rng'])
    config.update({'schema': SCHEMA, 'torch': torch.__version__, 'dtype': 'float32',
                   'pretrained_weights': 'none' if args.no_pretrained else 'ImageNet1K_V1',
                   'feature_memory': 's8/s16, with s32 top-down fusion; 320 spatial tokens',
                   'parameters': sum(p.numel() for p in model.parameters()),
                   'script_sha256': digest(__file__), 'device_name': torch.cuda.get_device_name(device)
                   if device.type == 'cuda' else str(device),
                   'checkpoint_selection': 'validation known-leaf top1, then lower token edit distance',
                   'tree_edit_normalization': 'unit ordered TED / sum of node counts; invalid=1',
                   'stratification_reference': 'first accepted reference for IDC/depth/leaves/frequency'})
    write_json(args.run_dir / 'config.json', config)
    write_json(args.run_dir / 'dataset-identity.json', identity)
    shutil.copy2(__file__, args.run_dir / 'ids_generation.py')
    write_json(args.run_dir / 'vocabulary.json', vocabulary)
    if start_epoch > args.epochs:
        raise ValueError('Checkpoint already reached the configured epoch limit')
    started = time.monotonic()
    print(json.dumps({'event': 'training_started', 'config': config, 'dataset': identity}, ensure_ascii=False), flush=True)
    for epoch in range(start_epoch, args.epochs + 1):
        epoch_start = time.monotonic()
        model.train()
        dataset.epoch = epoch
        loader = make_loader(dataset, args.batch_size, args.workers, True, args.seed + epoch)
        loss_sum, samples = 0., 0
        for step, (pixels, tokens, _) in enumerate(loader, 1):
            pixels, tokens = pixels.to(device, non_blocking=True), tokens.to(device, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            logits = model(pixels, tokens[:, :-1])
            loss = per_glyph_loss(logits, tokens[:, 1:])
            if not torch.isfinite(loss):
                raise RuntimeError('Non-finite loss')
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1., error_if_nonfinite=True)
            optimizer.step()
            scheduler.step()
            loss_sum += loss.item() * len(pixels)
            samples += len(pixels)
            global_step += 1
            if step == 1 or step % args.log_every == 0:
                status = {'state': 'training', 'epoch': epoch, 'step': step, 'steps_per_epoch': len(loader),
                          'loss': loss_sum / samples, 'global_step': global_step,
                          'elapsed_seconds': elapsed_before + time.monotonic() - started}
                write_json(args.run_dir / 'status.json', status)
                print(json.dumps(status), flush=True)
        train_seconds = time.monotonic() - epoch_start
        evaluation = None
        improved = False
        if epoch % args.eval_every == 0 or epoch == args.epochs:
            write_json(args.run_dir / 'status.json', {'state': 'validating', 'epoch': epoch})
            prediction = args.run_dir / 'validation-latest.jsonl'
            evaluation = evaluate(model, validation_loader, validation_rows, vocabulary, frequencies,
                                  args.beam_size, prediction)
            group = evaluation['groups'].get('known_leaves', evaluation['groups']['all'])
            key = (group['top1'], -group['token_edit'])
            if key > best:
                best, stale, improved = key, 0, True
                shutil.copy2(prediction, args.run_dir / 'validation-best.jsonl')
            else:
                stale += 1
        elapsed = elapsed_before + time.monotonic() - started
        record = {'epoch': epoch, 'loss': loss_sum / samples, 'train_seconds': train_seconds,
                  'validation': evaluation, 'best_selection': best, 'stale_evaluations': stale,
                  'elapsed_seconds': elapsed, 'global_step': global_step,
                  'cuda_peak_allocated_mib': torch.cuda.max_memory_allocated(device) / 2**20
                  if device.type == 'cuda' else None}
        with (args.run_dir / 'metrics.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + '\n')
        state = {'schema': SCHEMA, 'config': config, 'dataset_identity': identity, 'vocabulary': vocabulary,
                 'model': model.state_dict(), 'optimizer': optimizer.state_dict(), 'scheduler': scheduler.state_dict(),
                 'epoch': epoch, 'global_step': global_step, 'best': best, 'stale': stale,
                 'elapsed_seconds': elapsed, 'metrics': record, 'torch_rng': torch.get_rng_state(),
                 'cuda_rng': torch.cuda.get_rng_state_all() if device.type == 'cuda' else []}
        if not args.overfit_samples or evaluation is not None:
            save_checkpoint(args.run_dir / 'last.pt', state)
        if improved:
            save_checkpoint(args.run_dir / 'best.pt', state)
            write_json(args.run_dir / 'best-metrics.json', record)
        print(json.dumps({'event': 'epoch_complete', **record}, ensure_ascii=False), flush=True)
        if stale >= args.patience:
            break
    write_json(args.run_dir / 'status.json', {'state': 'completed', 'epoch': epoch,
                                             'best_selection': best, 'elapsed_seconds': elapsed,
                                             'test_evaluated': False})


def evaluate_checkpoint(args):
    """Explicit held-out evaluation or unlabeled plane-F prediction; never updates weights."""
    args.output.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(args.threads)
    checkpoint = torch.load(args.checkpoint, map_location='cpu', weights_only=False)
    splits, vocabulary, identity = load_data(args.data)
    saved_identity = checkpoint['dataset_identity']
    for key in ('manifest_sha256', 'vocabulary_sha256', 'table_hashes'):
        if identity[key] != saved_identity[key]:
            raise ValueError(f'Checkpoint dataset mismatch: {key}')
    if vocabulary != checkpoint['vocabulary']:
        raise ValueError('Checkpoint vocabulary mismatch')
    if checkpoint['config']['overfit_samples'] and args.split != 'smoke':
        raise ValueError('Smoke checkpoints may only evaluate the same training subset')
    config = checkpoint['config']
    model = model_from_config(config, len(vocabulary), pretrained=False)
    model.load_state_dict(checkpoint['model'])
    model.to(args.device).eval()
    frequencies = Counter(t for row in splits['train'] for t in set(row['leaf_tokens']))
    if args.split == 'smoke':
        count = config['overfit_samples']
        if not count:
            raise ValueError('Expected an overfit checkpoint')
        indices = random.Random(config['seed']).sample(range(len(splits['train'])), count)
        rows = [splits['train'][i] for i in indices]
    elif args.split == 'validation':
        rows = splits['validation']
    else:
        table = 'targets-planef.jsonl' if args.split == 'planef' else 'test.jsonl'
        manifest = json.loads((args.data / 'manifest.json').read_text())
        if digest(args.data / table) != manifest['tables'][table]['sha256']:
            raise ValueError(f'Frozen table changed: {table}')
        rows = read_jsonl(args.data / table)
    dataset = FontDataset(args.data, rows, vocabulary, config['seed'])
    loader = make_loader(dataset, args.batch_size, args.workers, False, config['seed'])
    provenance = {'schema': SCHEMA, 'checkpoint_sha256': digest(args.checkpoint),
                  'dataset_identity': identity, 'split': args.split, 'samples': len(rows),
                  'backbone': config['backbone'], 'checkpoint_epoch': checkpoint['epoch'],
                  'script_sha256': digest(__file__), 'beam_size': args.beam_size,
                  'scores_are_calibrated_probabilities': False}
    if args.split != 'planef':
        result = evaluate(model, loader, rows, vocabulary, frequencies, args.beam_size,
                          args.output / 'predictions.jsonl')
        provenance['metrics'] = result
    else:
        counts = Counter()
        with (args.output / 'predictions.jsonl').open('w', encoding='utf-8') as stream:
            for batch_index, (pixels, _, indices) in enumerate(loader):
                with torch.inference_mode():
                    memory = model.encode(pixels.to(args.device))
                    predictions = beam_decode(model, memory, vocabulary, args.beam_size)
                for index, prediction in zip(indices, predictions):
                    row = rows[index]
                    status = 'proposed_unverified' if prediction else 'no_valid_candidate'
                    counts[status] += 1
                    stream.write(json.dumps({'sample_id': row['sample_id'], 'codepoint': row['codepoint'],
                                             'image': row['image'], 'image_sha256': row['image_sha256'],
                                             'font_sha256': row['font_sha256'], 'status': status,
                                             'candidates': prediction}, ensure_ascii=False) + '\n')
                if batch_index % 25 == 0:
                    print(json.dumps({'event': 'prediction_progress', 'batches': batch_index + 1,
                                      'total_batches': len(loader)}), flush=True)
        provenance['prediction_counts'] = dict(counts)
        provenance['accuracy'] = None
    write_json(args.output / 'result.json', provenance)
    print(json.dumps(provenance, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    audit = sub.add_parser('audit')
    audit.add_argument('--data', type=Path, required=True)
    audit.add_argument('--output', type=Path, required=True)
    audit.add_argument('--verify-images', action='store_true')
    evaluation = sub.add_parser('evaluate')
    evaluation.add_argument('--data', type=Path, required=True)
    evaluation.add_argument('--checkpoint', type=Path, required=True)
    evaluation.add_argument('--output', type=Path, required=True)
    evaluation.add_argument('--split', choices=['validation', 'test', 'planef', 'smoke'], default='validation')
    evaluation.add_argument('--device', default='cuda')
    evaluation.add_argument('--batch-size', type=int, default=32)
    evaluation.add_argument('--workers', type=int, default=4)
    evaluation.add_argument('--threads', type=int, default=4)
    evaluation.add_argument('--beam-size', type=int, default=5)
    run = sub.add_parser('train')
    run.add_argument('--data', type=Path, required=True)
    run.add_argument('--run-dir', type=Path, required=True)
    run.add_argument('--backbone', choices=['resnet34', 'densenet121'], required=True)
    run.add_argument('--device', default='cuda')
    run.add_argument('--epochs', type=int, default=30)
    run.add_argument('--batch-size', type=int, default=32)
    run.add_argument('--eval-batch-size', type=int, default=32)
    run.add_argument('--workers', type=int, default=4)
    run.add_argument('--threads', type=int, default=4)
    run.add_argument('--seed', type=int, default=20261128)
    run.add_argument('--dim', type=int, default=256)
    run.add_argument('--layers', type=int, default=4)
    run.add_argument('--heads', type=int, default=4)
    run.add_argument('--max-tokens', type=int, default=32)
    run.add_argument('--beam-size', type=int, default=5)
    run.add_argument('--encoder-lr', type=float, default=2e-5)
    run.add_argument('--decoder-lr', type=float, default=2e-4)
    run.add_argument('--weight-decay', type=float, default=.01)
    run.add_argument('--warmup-epochs', type=int, default=1)
    run.add_argument('--patience', type=int, default=5)
    run.add_argument('--eval-every', type=int, default=1)
    run.add_argument('--log-every', type=int, default=200)
    run.add_argument('--no-pretrained', action='store_true')
    run.add_argument('--verify-images', action='store_true')
    run.add_argument('--overfit-samples', type=int, default=0)
    run.add_argument('--resume', type=Path)
    args = parser.parse_args()
    if args.command == 'audit':
        _, _, identity = load_data(args.data, args.verify_images, audit_test=True)
        write_json(args.output, identity)
        print(json.dumps(identity, ensure_ascii=False), flush=True)
    elif args.command == 'evaluate':
        evaluate_checkpoint(args)
    else:
        for key in ('epochs', 'batch_size', 'eval_batch_size', 'threads', 'dim', 'layers', 'heads',
                    'max_tokens', 'beam_size', 'patience', 'eval_every', 'log_every'):
            if getattr(args, key) < 1:
                parser.error(f'{key} must be positive')
        if args.max_tokens < 2 or args.dim % 4 or args.dim % args.heads:
            parser.error('Invalid decoder dimensions or token limit')
        train(args)


if __name__ == '__main__':
    main()
