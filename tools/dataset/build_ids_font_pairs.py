#!/usr/bin/env python3
"""Build font-domain IDS supervision and a separate unlabeled plane-F inventory."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unicodedata
from typing import Any

import PIL
from PIL import Image, ImageChops, ImageDraw, ImageFont, features
from fontTools.ttLib import TTFont

try:
    from .build_ids_reference_dataset import (DEFAULT_INDEX, DEFAULT_PUA, IDC_ARITY, ROOT,
                                              build_dataset, write_dataset)
except ImportError:
    from build_ids_reference_dataset import (DEFAULT_INDEX, DEFAULT_PUA, IDC_ARITY, ROOT,
                                             build_dataset, write_dataset)

SCHEMA = 'guji-image-ids-font-pairs/1'
FONT_DIR = ROOT / 'apps/guji-preview-grid/public/fonts'
# Unicode 17 unified/compatibility ideographs. Radicals/strokes are permitted as leaves only.
IDEOGRAPH_RANGES = [(0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF),
                    (0x20000, 0x2A6DF), (0x2A700, 0x2B73F), (0x2B740, 0x2B81F),
                    (0x2B820, 0x2CEAF), (0x2CEB0, 0x2EBEF), (0x2EBF0, 0x2EE5F),
                    (0x2F800, 0x2FA1F), (0x30000, 0x3134F), (0x31350, 0x323AF),
                    (0x323B0, 0x3347F)]


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open('w', encoding='utf-8') as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n')


def ideograph(cp: int) -> bool:
    return any(lo <= cp <= hi for lo, hi in IDEOGRAPH_RANGES)


def leaves(tree: dict[str, Any]) -> set[str]:
    if 'children' in tree:
        return set().union(*(leaves(child) for child in tree['children']))
    return {tree.get('char', tree.get('entity', ''))}


def known_leaf(token: str) -> bool:
    if len(token) != 1:
        return False
    cp = ord(token)
    return ideograph(cp) or 0x2E80 <= cp <= 0x2EFF or 0x2F00 <= cp <= 0x2FDF or 0x31C0 <= cp <= 0x31EF or cp == 0x3007


def depth(tree: dict[str, Any]) -> int:
    return 1 + max((depth(child) for child in tree.get('children', [])), default=0)


def label_options(reference: dict[str, Any] | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    accepted, rejected = [], []
    for candidate in (reference or {}).get('ids_candidates', []):
        if candidate['status'] != 'supported_tree':
            rejected.append({'ids': candidate['ids'], 'source_id': candidate['source_id'],
                             'reason': candidate['status']})
            continue
        unresolved = sorted(token for token in leaves(candidate['tree']) if not known_leaf(token))
        if unresolved:
            rejected.append({'ids': candidate['ids'], 'source_id': candidate['source_id'],
                             'reason': 'unresolved_leaf', 'leaves': unresolved})
        else:
            accepted.append(candidate)
    return accepted, rejected


def render_glyph(font: ImageFont.FreeTypeFont, cp: int, size: int) -> tuple[Image.Image, list[int]] | None:
    """Tight ink fit, preserving aspect ratio; no system fallback or contextual shaping."""
    box = font.getbbox(chr(cp))
    if box is None or box[2] <= box[0] or box[3] <= box[1]:
        return None
    image = Image.new('L', (box[2] - box[0], box[3] - box[1]), 255)
    ImageDraw.Draw(image).text((-box[0], -box[1]), chr(cp), font=font, fill=0)
    ink = ImageChops.invert(image).getbbox()
    if ink is None:
        return None
    image = image.crop(ink)
    margin = max(1, round(size / 16))
    image.thumbnail((size - margin * 2, size - margin * 2), Image.Resampling.LANCZOS)
    canvas = Image.new('L', (size, size), 255)
    canvas.paste(image, ((size - image.width) // 2, (size - image.height) // 2))
    return canvas, list(box)


def assign_splits(rows: list[dict[str, Any]], seed: int) -> dict[str, Any]:
    """Keep identical images, shared IDS, and compatibility aliases in one split."""
    parent = list(range(len(rows)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    owners: dict[tuple[str, str], int] = {}
    for i, row in enumerate(rows):
        cp = int(row['codepoint'][2:], 16)
        keys = [('raster', row['raster_sha256']), ('codepoint', row['codepoint']),
                ('compatibility', unicodedata.normalize('NFKC', chr(cp)))]
        keys += [('ids', ids) for ids in row['target_ids']]
        for key in keys:
            if key in owners:
                parent[find(i)] = find(owners[key])
            else:
                owners[key] = i

    groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for i, row in enumerate(rows):
        groups[find(i)].append(row)
    for group in groups.values():
        group_id = min(row['sample_id'] for row in group)
        fraction = int(hashlib.sha256(f'{seed}:{group_id}'.encode()).hexdigest()[:16], 16) / 2**64
        split = 'train' if fraction < 0.9 else ('validation' if fraction < 0.95 else 'test')
        for row in group:
            row['split'] = split
            row['split_group'] = group_id

    train_leaves = {leaf for row in rows if row['split'] == 'train' for leaf in row['leaf_tokens']}
    train_ids = {ids for row in rows if row['split'] == 'train' for ids in row['target_ids']}
    for row in rows:
        row['evaluation_target_ids'] = [ref['ids'] for ref in row['ids_references']
                                         if set(ref['leaf_tokens']) <= train_leaves]
        row['component_coverage'] = ('all_references_known' if set(row['leaf_tokens']) <= train_leaves
                                     else 'some_references_known' if row['evaluation_target_ids']
                                     else 'unseen_leaf')
        if row['split'] != 'train' and train_ids.intersection(row['target_ids']):
            raise AssertionError('An IDS sequence leaked into evaluation')

    return {'group_count': len(groups), 'largest_group': max(map(len, groups.values()), default=0),
            'groups_with_multiple_codepoints': sum(len(group) > 1 for group in groups.values()),
            'training_leaf_count': len(train_leaves),
            'splits': {split: {'samples': len(subset),
                               'unique_ids': len({ids for row in subset for ids in row['target_ids']}),
                               'component_coverage': dict(Counter(row['component_coverage'] for row in subset))}
                       for split in ('train', 'validation', 'test')
                       for subset in [[row for row in rows if row['split'] == split]]}}


def build_font_pairs(fonts: dict[str, Path], index: Path, pua: Path, output: Path,
                     seed: int = 20261128, image_size: int = 128) -> dict[str, Any]:
    if output.exists():
        raise ValueError(f'Output already exists; choose a new version: {output}')
    if set(fonts) != {'0', '2', 'f'} or image_size < 32:
        raise ValueError('Require fonts 0, 2, f and image_size >= 32')
    paths = {**{f'plane{tag}': path for tag, path in fonts.items()}, 'index': index, 'pua': pua}
    hashes = {key: digest(path) for key, path in paths.items()}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.ids-font-', dir=output.parent) as temp_name:
        temp = Path(temp_name)
        reference_manifest, references = build_dataset(index, pua)
        write_dataset(temp / 'references', reference_manifest, references)
        by_cp = {int(row['codepoint'], 16): row for row in references}
        pairs, targets, reference_checks, unmatched, rejected, inventory = [], [], [], [], [], {}
        # Route overlapping Unicode codepoints through plane 0, then 2. Plane F is never a source.
        routed: set[int] = set()
        for tag in ('0', '2', 'f'):
            path = fonts[tag]
            with TTFont(path) as ft:
                cmap = dict(ft.getBestCmap() or {})
            font = ImageFont.truetype(str(path), image_size * 2, layout_engine=ImageFont.Layout.BASIC)
            inventory[tag] = {'cmap_entries': len(cmap), 'selected_glyphs': 0, 'empty_glyphs': 0,
                              'labeled_glyphs': 0, 'unlabeled_glyphs': 0}
            for cp, glyph_name in sorted(cmap.items()):
                if tag == 'f':
                    if not 0xF0000 <= cp <= 0xFFFFD:
                        continue
                elif not ideograph(cp) or cp in routed:
                    continue
                if tag != 'f':
                    routed.add(cp)
                if glyph_name == '.notdef':
                    continue
                inventory[tag]['selected_glyphs'] += 1
                reference = by_cp.get(cp)
                accepted, bad = label_options(reference)
                sample_id = f'font{tag}-U{cp:04X}'
                for item in bad:
                    rejected.append({'sample_id': sample_id, 'codepoint': f'U+{cp:04X}', **item})
                rendered = render_glyph(font, cp, image_size)
                if rendered is None:
                    inventory[tag]['empty_glyphs'] += 1
                    unmatched.append({'sample_id': sample_id, 'codepoint': f'U+{cp:04X}',
                                      'reason': 'empty_glyph', 'font_plane': tag})
                    continue
                image, bbox = rendered
                relative = Path('images') / f'plane{tag}' / f'{cp:04X}.png'
                image_path = temp / relative
                image_path.parent.mkdir(parents=True, exist_ok=True)
                image.save(image_path, compress_level=1)
                row = {'sample_id': sample_id, 'codepoint': f'U+{cp:04X}', 'text': chr(cp),
                       'font_plane': tag, 'glyph_name': glyph_name, 'image': relative.as_posix(),
                       'image_sha256': digest(image_path),
                       'raster_sha256': hashlib.sha256(image.tobytes()).hexdigest(),
                       'source_bbox': bbox, 'font_sha256': hashes[f'plane{tag}'],
                       'domain': 'guji-small-font', 'human_verified': False}
                ids_refs = [{'ids': c['ids'], 'source_id': c['source_id'],
                             'leaf_tokens': sorted(leaves(c['tree'])), 'depth': depth(c['tree']),
                             'operator_count': c['operator_count']} for c in accepted]
                if tag == 'f':
                    # Even the single hand-maintained mapping is not used for supervised training.
                    row.update({'split': 'prediction', 'target_ids': [], 'label_status': 'unlabeled'})
                    if reference:
                        reference_checks.append({**row, 'split': 'reference_check',
                                                 'reference_candidates': reference['ids_candidates'],
                                                 'label_status': 'project_reference_check_only'})
                    else:
                        targets.append(row)
                    inventory[tag]['unlabeled_glyphs'] += int(not reference)
                    inventory[tag]['labeled_glyphs'] += int(bool(reference))
                elif accepted:
                    row.update({'target_ids': sorted({c['ids'] for c in accepted}),
                                'ids_references': ids_refs,
                                'leaf_tokens': sorted({token for c in ids_refs for token in c['leaf_tokens']}),
                                'label_status': 'dictionary_reference_not_font_verified'})
                    pairs.append(row)
                    inventory[tag]['labeled_glyphs'] += 1
                else:
                    unmatched.append({**row, 'reason': 'no_reference' if reference is None else 'no_resolved_ids'})
                    inventory[tag]['unlabeled_glyphs'] += 1
            print(json.dumps({'plane': tag, **inventory[tag]}, ensure_ascii=False), flush=True)

        split_summary = assign_splits(pairs, seed)
        if any(not split_summary['splits'][split]['samples'] for split in ('train', 'validation', 'test')):
            raise ValueError('Dataset too small for three nonempty group-disjoint splits')
        # The only use of plane F at build time is input rendering and duplicate diagnostics.
        raster_sources: dict[str, list[str]] = defaultdict(list)
        for row in pairs:
            raster_sources[row['raster_sha256']].append(row['sample_id'])
        for row in targets + reference_checks:
            row['identical_source_images'] = raster_sources.get(row['raster_sha256'], [])
            # Pixel equality is an audit hint, never an automatic IDS annotation.
        splits = {split: [row for row in pairs if row['split'] == split]
                  for split in ('train', 'validation', 'test')}
        all_leaves = sorted({token for row in splits['train'] for token in row['leaf_tokens']})
        tokens = ['[PAD]', '[BOS]', '[EOS]', '[UNK]'] + list(IDC_ARITY) + all_leaves
        vocabulary = {'schema': 'guji-ids-decoder-vocabulary/1', 'source': 'train split only',
                      'tokens': {token: i for i, token in enumerate(tokens)}, 'idc_arity': IDC_ARITY,
                      'unknown_policy': 'Do not map unknown target leaves to UNK during loss/evaluation; report separately.'}
        (temp / 'vocabulary.json').write_text(json.dumps(vocabulary, ensure_ascii=False, indent=2) + '\n')
        tables = {'pairs.jsonl': pairs, **{f'{k}.jsonl': v for k, v in splits.items()},
                  'targets-planef.jsonl': targets, 'planef-reference-check.jsonl': reference_checks,
                  'unmatched.jsonl': unmatched, 'rejected-references.jsonl': rejected}
        for name, rows in tables.items():
            write_jsonl(temp / name, rows)
        for key, path in paths.items():
            if digest(path) != hashes[key]:
                raise RuntimeError(f'Source changed during export: {path}')
        manifest = {
            'schema': SCHEMA, 'seed': seed, 'purpose': 'Predict IDS for unlabeled small-font plane-F glyphs.',
            'sources': {key: {'path': str(path.resolve()), 'sha256': hashes[key]} for key, path in paths.items()},
            'renderer': {'image_size': image_size, 'raster_font_size': image_size * 2,
                         'mode': 'L', 'background': 255, 'ink': 0, 'margin': round(image_size / 16),
                         'normalization': 'tight ink box, aspect-preserving fit and centered padding',
                         'layout_engine': 'Pillow BASIC, no shaping or fallback',
                         'pillow': PIL.__version__, 'freetype': features.version('freetype2')},
            'policy': {'supervised_fonts': ['0', '2'], 'target_range': ['F0000', 'FFFFD'],
                       'font_routing': ['0', '2'], 'scans_used': False,
                       'labels': 'Preserve all resolved classical IDS references; no automatic canonicalization.',
                       'unresolved_labels': 'Exclude entities, PUA leaves and ambiguous symbols from primary supervision; preserve in audit.',
                       'split': '90/5/5 hash by connected groups sharing codepoint, NFKC alias, IDS sequence or exact normalized raster.',
                       'near_duplicate_limit': 'Different raster hashes do not prove different glyph shapes; near-duplicate search remains future work.',
                       'plane_f': 'Never training labels; known project references reserved separately, no pseudo-labels.',
                       'validation': 'Only validation may select hyperparameters/checkpoints; test held until final comparison.',
                       'vocabulary': 'Training labels only; holdout leaf coverage is explicit.'},
            'inventory': inventory,
            'summary': {'labeled_samples': len(pairs), 'prediction_samples': len(targets),
                        'plane_f_reference_checks': len(reference_checks), 'unmatched_samples': len(unmatched),
                        'rejected_references': len(rejected),
                        'rejected_reasons': dict(Counter(r['reason'] for r in rejected)),
                        'plane_f_with_identical_source_image': sum(bool(r['identical_source_images']) for r in targets),
                        **split_summary},
            'tables': {name: {'rows': len(rows), 'sha256': digest(temp / name)} for name, rows in tables.items()},
            'vocabulary_sha256': digest(temp / 'vocabulary.json'),
            'reference_table_sha256': digest(temp / 'references/references.jsonl'),
            'builder_sha256': digest(Path(__file__)),
        }
        (temp / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + '\n')
        temp.rename(output)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--font-dir', type=Path, default=FONT_DIR)
    parser.add_argument('--index', type=Path, default=DEFAULT_INDEX)
    parser.add_argument('--pua', type=Path, default=DEFAULT_PUA)
    parser.add_argument('--output', type=Path, default=ROOT / 'var/datasets/ids-font-planef-v1')
    parser.add_argument('--seed', type=int, default=20261128)
    parser.add_argument('--image-size', type=int, default=128)
    args = parser.parse_args()
    result = build_font_pairs({tag: args.font_dir / f'guji-plane{tag}.ttf' for tag in ('0', '2', 'f')},
                              args.index, args.pua, args.output, args.seed, args.image_size)
    print(json.dumps(result['summary'], ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
