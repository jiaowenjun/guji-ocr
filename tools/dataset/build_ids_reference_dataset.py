#!/usr/bin/env python3
"""Export a provenance-preserving IDS reference table for image-to-IDS work."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tempfile
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INDEX = ROOT / 'apps/ids-font-tools/web/public/ids-unicode-index.json'
DEFAULT_PUA = ROOT / 'apps/ids-font-tools/web/public/guji-pua-ids.json'
DEFAULT_OUTPUT = ROOT / 'var/datasets/ids-reference'

IDC_ARITY = {
    '⿰': 2, '⿱': 2, '⿲': 3, '⿳': 3,
    '⿴': 2, '⿵': 2, '⿶': 2, '⿷': 2, '⿸': 2, '⿹': 2, '⿺': 2, '⿻': 2,
}
IDC_BLOCK = range(0x2FF0, 0x3000)
SCHEMA = 'guji-image-ids-reference/1'


class _MalformedIDS(Exception):
    pass


def parse_ids(sequence: str) -> dict[str, Any]:
    """Parse supported IDS as an ordered tree while preserving the source string."""
    chars = list(sequence)
    unsupported = sorted({ch for ch in chars if ord(ch) in IDC_BLOCK and ch not in IDC_ARITY})
    if unsupported:
        return {'status': 'unsupported_operator', 'unsupported_operators': unsupported}

    counts = {'operators': 0, 'leaves': 0}

    def parse_at(index: int) -> tuple[dict[str, Any], int]:
        if index >= len(chars):
            raise _MalformedIDS
        char = chars[index]
        arity = IDC_ARITY.get(char)
        if arity is not None:
            children = []
            cursor = index + 1
            for _ in range(arity):
                child, cursor = parse_at(cursor)
                children.append(child)
            counts['operators'] += 1
            return {'operator': char, 'children': children}, cursor
        if char == '&':
            entity_start = index
            entity_end = next((i for i in range(index + 1, len(chars)) if chars[i] == ';'), None)
            if entity_end is None:
                raise _MalformedIDS
            counts['leaves'] += 1
            return {'entity': ''.join(chars[entity_start:entity_end + 1])}, entity_end + 1
        counts['leaves'] += 1
        return {'char': char}, index + 1

    try:
        tree, end = parse_at(0)
    except _MalformedIDS:
        return {'status': 'malformed'}
    if end != len(chars):
        return {'status': 'not_single_tree'}
    status = 'supported_tree' if counts['operators'] else 'atomic_reference'
    return {'status': status, 'tree': tree, **counts}


def _codepoint(value: str) -> tuple[int, str, str]:
    raw = value.strip().upper()
    if raw.startswith('U+') or raw.startswith('U-'):
        raw = raw[2:]
    number = int(raw, 16)
    if number > 0x10FFFF or 0xD800 <= number <= 0xDFFF:
        raise ValueError(f'Not a Unicode scalar value: {value!r}')
    return number, f'{number:04X}', chr(number)


def _source_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path.resolve())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _new_target(targets: dict[str, dict[str, Any]], value: str) -> dict[str, Any]:
    number, cp, char = _codepoint(value)
    del number
    return targets.setdefault(cp, {'codepoint': cp, 'char': char, 'ids_candidates': {}})


def _add_candidate(target: dict[str, Any], ids: str, source_id: str,
                   font_covered: bool | None, sequence_targets: list[str]) -> None:
    key = (ids, source_id)
    parsed = parse_ids(ids)
    target['ids_candidates'][key] = {
        'ids': ids,
        'source_id': source_id,
        'status': parsed['status'],
        'tree': parsed.get('tree'),
        'operator_count': parsed.get('operators'),
        'leaf_count': parsed.get('leaves'),
        'unsupported_operators': parsed.get('unsupported_operators', []),
        'font_covered': font_covered,
        'sequence_targets': sequence_targets,
    }


def build_dataset(index_path: Path, pua_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    index_data = json.loads(index_path.read_text(encoding='utf-8'))
    pua_data = json.loads(pua_path.read_text(encoding='utf-8'))
    if not isinstance(index_data.get('index'), dict):
        raise ValueError('IDS Unicode index must contain an index object')
    if not isinstance(pua_data.get('index'), dict):
        raise ValueError('Project PUA IDS file must contain an index object')

    targets: dict[str, dict[str, Any]] = {}
    sequence_targets: dict[str, set[str]] = {}
    for ids, rows in index_data['index'].items():
        for row in rows:
            if not isinstance(row, list) or len(row) != 2:
                raise ValueError(f'Invalid reverse-index row for {ids!r}: {row!r}')
            _, cp, _ = _codepoint(str(row[0]))
            sequence_targets.setdefault(ids, set()).add(cp)

    pua_targets: dict[str, set[str]] = {}
    for ids, values in pua_data['index'].items():
        if not isinstance(values, list):
            raise ValueError(f'Invalid project PUA target list for {ids!r}')
        for value in values:
            _, cp, _ = _codepoint(str(value))
            number = int(cp, 16)
            if not (0xE000 <= number <= 0xF8FF or 0xF0000 <= number <= 0xFFFFD or
                    0x100000 <= number <= 0x10FFFD):
                raise ValueError(f'Project PUA IDS points outside private-use ranges: {value!r}')
            pua_targets.setdefault(ids, set()).add(cp)
            sequence_targets.setdefault(ids, set()).add(cp)

    for ids, cp_codes in sequence_targets.items():
        linked = sorted(cp_codes)
        index_rows = index_data['index'].get(ids, [])
        for row in index_rows:
            target = _new_target(targets, str(row[0]))
            _add_candidate(target, ids, 'chise-cjkvi-reverse-index', bool(row[1]), linked)
        for cp in sorted(pua_targets.get(ids, set())):
            target = _new_target(targets, cp)
            _add_candidate(target, ids, 'guji-project-pua', None, linked)

    pua_codepoints = {cp for values in pua_targets.values() for cp in values}
    rows = []
    status_counts: dict[str, int] = {}
    for cp in sorted(targets, key=lambda value: int(value, 16)):
        target = targets[cp]
        candidates = sorted(target.pop('ids_candidates').values(),
                           key=lambda item: (item['ids'], item['source_id']))
        for candidate in candidates:
            status_counts[candidate['status']] = status_counts.get(candidate['status'], 0) + 1
        target['ids_candidates'] = candidates
        target['is_private_use'] = cp in pua_codepoints
        rows.append(target)

    candidate_count = sum(len(row['ids_candidates']) for row in rows)
    ambiguous_sequences = sum(len(codes) > 1 for codes in sequence_targets.values())
    unique_sequence_status: dict[str, int] = {}
    for ids in sequence_targets:
        status = parse_ids(ids)['status']
        unique_sequence_status[status] = unique_sequence_status.get(status, 0) + 1
    summary = {
        'target_codepoints': len(rows),
        'ids_candidates': candidate_count,
        'unique_ids_sequences': len(sequence_targets),
        'codepoints_with_multiple_ids': sum(len({candidate['ids'] for candidate in row['ids_candidates']}) > 1
                                            for row in rows),
        'codepoints_with_multiple_reference_records': sum(len(row['ids_candidates']) > 1 for row in rows),
        'ids_sequences_with_multiple_targets': ambiguous_sequences,
        'project_pua_codepoints': len(pua_codepoints),
        'unique_sequence_status_counts': dict(sorted(unique_sequence_status.items())),
        'candidate_status_counts': dict(sorted(status_counts.items())),
        'supported_tree_candidates': status_counts.get('supported_tree', 0),
        'supported_tree_sequences': unique_sequence_status.get('supported_tree', 0),
    }
    manifest = {
        'schema': SCHEMA,
        'policy': {
            'classical_idc': IDC_ARITY,
            'unsupported_idc_range': ['2FF0', '2FFF'],
            'preserve_source_sequence': True,
            'multiple_references': 'Keep every source and original sequence; do not pick a single canonical answer.',
            'candidate_use': 'Only supported_tree is eligible for the first retrieval baseline; other statuses remain auditable.',
            'fallback_policy': 'chise-fallback.json is excluded because it selects one recursive rendering fallback per codepoint, not an independent multi-reference source.',
        },
        'sources': [
            {'source_id': 'chise-cjkvi-reverse-index', 'path': _source_path(index_path),
             'sha256': _sha256(index_path), 'description': index_data.get('note')},
            {'source_id': 'guji-project-pua', 'path': _source_path(pua_path),
             'sha256': _sha256(pua_path), 'description': pua_data.get('note')},
        ],
        'summary': summary,
    }
    return manifest, rows


def write_dataset(output: Path, manifest: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.ids-reference-', dir=output) as temp_name:
        temp = Path(temp_name)
        (temp / 'references.jsonl').write_text(
            ''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in rows),
            encoding='utf-8')
        (temp / 'manifest.json').write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
            encoding='utf-8')
        for name in ('references.jsonl', 'manifest.json'):
            (temp / name).replace(output / name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--index', type=Path, default=DEFAULT_INDEX,
                        help='CHISE/cjkvi IDS reverse-index JSON')
    parser.add_argument('--pua', type=Path, default=DEFAULT_PUA,
                        help='project-maintained IDS to PUA JSON')
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    manifest, rows = build_dataset(args.index, args.pua)
    write_dataset(args.output, manifest, rows)
    print(json.dumps(manifest['summary'], ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
