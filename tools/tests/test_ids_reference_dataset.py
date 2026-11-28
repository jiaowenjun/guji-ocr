import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dataset'))
from build_ids_reference_dataset import build_dataset, parse_ids, write_dataset
from build_ids_scan_pairs import build_pairs


class ParseIdsTests(unittest.TestCase):
    def test_parses_nested_classical_idc_in_source_order(self):
        parsed = parse_ids('⿰亻⿱一丁')
        self.assertEqual(parsed['status'], 'supported_tree')
        self.assertEqual(parsed['operators'], 2)
        self.assertEqual(parsed['leaves'], 3)
        self.assertEqual(parsed['tree'], {
            'operator': '⿰',
            'children': [{'char': '亻'}, {
                'operator': '⿱', 'children': [{'char': '一'}, {'char': '丁'}],
            }],
        })

    def test_separates_unsupported_incomplete_and_non_tree_inputs(self):
        self.assertEqual(parse_ids('⿼一')['status'], 'unsupported_operator')
        self.assertEqual(parse_ids('⿰一')['status'], 'malformed')
        self.assertEqual(parse_ids('千北')['status'], 'not_single_tree')

    def test_html_atom_is_preserved_as_one_leaf(self):
        parsed = parse_ids('⿰亻&CDP-8BF0;')
        self.assertEqual(parsed['status'], 'supported_tree')
        self.assertEqual(parsed['tree']['children'][1], {'entity': '&CDP-8BF0;'})


class ReferenceDatasetTests(unittest.TestCase):
    def test_keeps_multireferences_ambiguity_and_project_pua_provenance(self):
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            index_path = temp / 'index.json'
            pua_path = temp / 'pua.json'
            index_path.write_text(json.dumps({
                'note': 'merged',
                'index': {
                    '⿰亻亭': [['505C', 1], ['F1CDC', 0]],
                    '⿱⿱亠口了': [['4EAC', 1]],
                    '千北': [['4E56', 1]],
                },
            }), encoding='utf-8')
            pua_path.write_text(json.dumps({
                'note': 'project labels',
                'index': {'⿰亻亭': ['F1CDC']},
            }), encoding='utf-8')
            manifest, rows = build_dataset(index_path, pua_path)
            by_cp = {row['codepoint']: row for row in rows}
            pua = by_cp['F1CDC']
            self.assertEqual(len(pua['ids_candidates']), 2)
            self.assertEqual({c['source_id'] for c in pua['ids_candidates']},
                             {'chise-cjkvi-reverse-index', 'guji-project-pua'})
            self.assertTrue(pua['is_private_use'])
            self.assertEqual(manifest['summary']['ids_sequences_with_multiple_targets'], 1)
            self.assertEqual(by_cp['4E56']['ids_candidates'][0]['status'], 'not_single_tree')
            self.assertEqual(manifest['summary']['supported_tree_candidates'], 4)

    def test_writes_a_stable_jsonl_and_manifest_pair(self):
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            index_path, pua_path = temp / 'index.json', temp / 'pua.json'
            index_path.write_text(json.dumps({'index': {'⿰人子': [['4F17', 1]]}}), encoding='utf-8')
            pua_path.write_text(json.dumps({'index': {}}), encoding='utf-8')
            output = temp / 'out'
            manifest, rows = build_dataset(index_path, pua_path)
            write_dataset(output, manifest, rows)
            saved = json.loads((output / 'references.jsonl').read_text(encoding='utf-8'))
            self.assertEqual(saved['ids_candidates'][0]['ids'], '⿰人子')
            self.assertEqual(json.loads((output / 'manifest.json').read_text(encoding='utf-8')),
                             manifest)


class ScanPairsTests(unittest.TestCase):
    def test_materializes_only_single_codepoint_labeled_crops_as_weak_pairs(self):
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            ocr, refs, output = temp / 'ocr', temp / 'refs', temp / 'pairs'
            page = ocr / 'objects' / '0312' / 'fingerprint'
            page.mkdir(parents=True)
            refs.mkdir(parents=True)
            scan = Image.new('RGB', (20, 20), 'white')
            for x in range(4, 8):
                for y in range(5, 9):
                    scan.putpixel((x, y), (0, 0, 0))
            scan.save(page / 'scan.png')
            image_hash = __import__('hashlib').sha256((page / 'scan.png').read_bytes()).hexdigest()
            source_bytes = 'sample source'.encode('utf-8')
            (page / 'source.gj').write_bytes(source_bytes)
            source_hash = __import__('hashlib').sha256(source_bytes).hexdigest()
            (page / 'scan.json').write_text(json.dumps({
                'page': 312, 'domain': 'scan', 'image': 'scan.png', 'image_sha256': image_hash,
                'source_sha256': source_hash,
                'width': 20, 'height': 20, 'geometry_status': 'proposed',
                'band_geometry_status': 'proposed', 'quality_flags': [],
                'glyphs': [
                    {'id': 'g0', 'order': 0, 'text': '人', 'bbox': [4.2, 5.1, 8, 9]},
                    {'id': 'g1', 'order': 1, 'text': '甲乙', 'bbox': [1, 1, 3, 3]},
                    {'id': 'g2', 'order': 2, 'text': '山', 'bbox': [1, 1, 3, 3]},
                ],
            }), encoding='utf-8')
            (ocr / 'manifest.json').write_text(json.dumps({
                'errors': [], 'pages': [{'page': 312, 'path': 'objects/0312/fingerprint',
                                         'fingerprint': 'fingerprint',
                                         'source_sha256': source_hash,
                                         'image_sha256': image_hash,
                                         'split_group': 'kangxi-wuyingdian-development'}],
            }), encoding='utf-8')
            (refs / 'manifest.json').write_text(json.dumps({'schema': 'guji-image-ids-reference/1'}), encoding='utf-8')
            (refs / 'references.jsonl').write_text('\n'.join([
                json.dumps({'codepoint': '4EBA', 'ids_candidates': [
                    {'ids': '⿰亻人', 'source_id': 'a', 'status': 'supported_tree', 'font_covered': True},
                    {'ids': '⿱人一', 'source_id': 'b', 'status': 'supported_tree', 'font_covered': False},
                ]}),
                json.dumps({'codepoint': '5C71', 'ids_candidates': [
                    {'ids': '山海', 'source_id': 'a', 'status': 'not_single_tree', 'font_covered': True},
                ]}),
            ]) + '\n', encoding='utf-8')
            manifest, pairs, unmatched = build_pairs(ocr, refs, output)
            self.assertEqual(manifest['summary']['labeled_samples'], 1)
            self.assertEqual(pairs[0]['target_ids'], ['⿰亻人', '⿱人一'])
            self.assertEqual(pairs[0]['alignment_status'], 'proposed')
            self.assertFalse(pairs[0]['human_verified'])
            self.assertEqual({row['reason'] for row in unmatched},
                             {'not_single_codepoint', 'no_supported_ids'})
            with Image.open(output / pairs[0]['image']) as crop:
                self.assertEqual(crop.size, (4, 4))


if __name__ == '__main__':
    unittest.main()
