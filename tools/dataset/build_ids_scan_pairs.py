#!/usr/bin/env python3
"""Build traceable weakly supervised IDS pairs from the frozen OCR layout export."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OCR = ROOT / 'var/datasets/kangxi-ocr'
DEFAULT_REFERENCES = ROOT / 'var/datasets/ids-reference'
DEFAULT_OUTPUT = ROOT / 'var/datasets/ids-scan-pairs'
SCHEMA = 'guji-image-ids-scan-pairs/1'


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding='utf-8'))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line]


def _crop_box(glyph: dict[str, Any], width: int, height: int) -> list[int] | None:
    bbox = glyph.get('bbox')
    if not isinstance(bbox, list) or len(bbox) != 4:
        return None
    if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in bbox):
        return None
    left, top, right, bottom = bbox
    box = [max(0, math.floor(left)), max(0, math.floor(top)),
           min(width, math.ceil(right)), min(height, math.ceil(bottom))]
    return box if box[2] > box[0] and box[3] > box[1] else None


def _safe_id(value: str) -> str:
    return re.sub(r'[^A-Za-z0-9._-]+', '_', value).strip('._') or 'glyph'


def build_pairs(ocr_root: Path, references_root: Path, output_root: Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    ocr_manifest_path = ocr_root / 'manifest.json'
    reference_manifest_path = references_root / 'manifest.json'
    references_path = references_root / 'references.jsonl'
    ocr_manifest = read_json(ocr_manifest_path)
    reference_manifest = read_json(reference_manifest_path)
    if ocr_manifest.get('errors'):
        raise ValueError('OCR dataset manifest contains failed pages')
    if reference_manifest.get('schema') != 'guji-image-ids-reference/1':
        raise ValueError('Unsupported IDS reference dataset schema')

    by_codepoint = {row['codepoint']: row for row in jsonl(references_path)}
    pairs: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    summary = {
        'pages_seen': 0, 'glyph_slots_seen': 0, 'single_codepoint_glyphs': 0,
        'labeled_samples': 0, 'no_ids_reference': 0, 'no_supported_ids': 0,
        'not_single_codepoint': 0, 'invalid_bbox': 0,
    }
    output_root.mkdir(parents=True, exist_ok=True)

    for page_record in sorted(ocr_manifest['pages'], key=lambda item: item['page']):
        page_root = ocr_root / page_record['path']
        annotation = read_json(page_root / 'scan.json')
        if annotation.get('domain') != 'scan' or annotation.get('page') != page_record['page']:
            raise ValueError(f"Unexpected scan annotation for page {page_record['page']}")
        image_path = page_root / annotation['image']
        image_hash = sha256(image_path)
        if image_hash != annotation.get('image_sha256'):
            raise ValueError(f"Stale scan image hash for page {page_record['page']}")
        if page_record.get('image_sha256') and image_hash != page_record['image_sha256']:
            raise ValueError(f"Scan image differs from OCR manifest for page {page_record['page']}")
        if page_record.get('source_sha256') and annotation.get('source_sha256') != page_record['source_sha256']:
            raise ValueError(f"Source annotation differs from OCR manifest for page {page_record['page']}")
        source_text_path = page_root / 'source.gj'
        if annotation.get('source_sha256'):
            if not source_text_path.is_file() or sha256(source_text_path) != annotation['source_sha256']:
                raise ValueError(f"Source .gj hash differs from scan annotation for page {page_record['page']}")
        with Image.open(image_path) as source_image:
            image = source_image.convert('RGB')
            width, height = image.size
            if [width, height] != [annotation['width'], annotation['height']]:
                raise ValueError(f"Scan dimensions differ from annotation for page {page_record['page']}")
            summary['pages_seen'] += 1
            for glyph in annotation['glyphs']:
                summary['glyph_slots_seen'] += 1
                text = glyph.get('text', '')
                common = {
                    'page': page_record['page'], 'glyph_id': glyph.get('id'), 'text': text,
                    'geometry_status': glyph.get('geometry_status', annotation.get('geometry_status', 'unknown')),
                    'band_geometry_status': annotation.get('band_geometry_status', 'unknown'),
                    'quality_flags': annotation.get('quality_flags', []),
                    'split_group': annotation.get('split_group', page_record.get('split_group')),
                }
                if len(text) != 1:
                    summary['not_single_codepoint'] += 1
                    unmatched.append({**common, 'reason': 'not_single_codepoint'})
                    continue
                summary['single_codepoint_glyphs'] += 1
                cp = f'{ord(text):04X}'
                reference = by_codepoint.get(cp)
                if reference is None:
                    summary['no_ids_reference'] += 1
                    unmatched.append({**common, 'codepoint': f'U+{cp}', 'reason': 'no_ids_reference'})
                    continue
                supported = [candidate for candidate in reference['ids_candidates']
                             if candidate['status'] == 'supported_tree']
                if not supported:
                    summary['no_supported_ids'] += 1
                    unmatched.append({**common, 'codepoint': f'U+{cp}', 'reason': 'no_supported_ids',
                                      'references': [{k: candidate[k] for k in ('ids', 'source_id', 'status')}
                                                     for candidate in reference['ids_candidates']]})
                    continue
                box = _crop_box(glyph, width, height)
                if box is None:
                    summary['invalid_bbox'] += 1
                    unmatched.append({**common, 'codepoint': f'U+{cp}', 'reason': 'invalid_bbox'})
                    continue
                glyph_id = glyph.get('id', str(glyph.get('order', 'glyph')))
                safe_glyph_id = _safe_id(glyph_id)
                page_prefix = f"p{page_record['page']:04d}-"
                sample_id = safe_glyph_id if safe_glyph_id.startswith(page_prefix) else page_prefix + safe_glyph_id
                relative_image = Path('crops') / f"{page_record['page']:04d}" / f'{safe_glyph_id}.png'
                crop_path = output_root / relative_image
                crop_path.parent.mkdir(parents=True, exist_ok=True)
                image.crop(tuple(box)).save(crop_path, format='PNG')
                target_ids = sorted({candidate['ids'] for candidate in supported})
                pairs.append({
                    'sample_id': sample_id,
                    'image': relative_image.as_posix(),
                    'image_sha256': sha256(crop_path),
                    'text': text,
                    'codepoint': f'U+{cp}',
                    'target_ids': target_ids,
                    'ids_references': [{
                        'ids': candidate['ids'], 'source_id': candidate['source_id'],
                        'font_covered': candidate['font_covered'],
                    } for candidate in supported],
                    'source': {
                        'page': page_record['page'],
                        'page_fingerprint': page_record['fingerprint'],
                        'scan_image': f"{page_record['path']}/{annotation['image']}",
                        'scan_image_sha256': image_hash,
                        'bbox_xyxy': box,
                        'glyph_id': glyph['id'],
                    },
                    'alignment_status': common['geometry_status'],
                    'band_geometry_status': common['band_geometry_status'],
                    'quality_flags': common['quality_flags'],
                    'split_group': common['split_group'],
                    'human_verified': False,
                })
                summary['labeled_samples'] += 1

    result_manifest = {
        'schema': SCHEMA,
        'weak_supervision_policy': 'OCR-projected glyph boxes and transcription are proposals; no sample is human verified.',
        'split_policy': 'All source pages belong to the existing development group; do not use these samples as held-out evaluation.',
        'sources': {
            'ocr_manifest_sha256': sha256(ocr_manifest_path),
            'ids_reference_manifest_sha256': sha256(reference_manifest_path),
            'ids_references_sha256': sha256(references_path),
        },
        'summary': summary,
    }
    (output_root / 'pairs.jsonl').write_text(
        ''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in pairs), encoding='utf-8')
    (output_root / 'unmatched.jsonl').write_text(
        ''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in unmatched), encoding='utf-8')
    (output_root / 'manifest.json').write_text(
        json.dumps(result_manifest, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return result_manifest, pairs, unmatched


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ocr-output', type=Path, default=DEFAULT_OCR)
    parser.add_argument('--references', type=Path, default=DEFAULT_REFERENCES)
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    manifest, _, _ = build_pairs(args.ocr_output, args.references, args.output)
    print(json.dumps(manifest['summary'], ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
