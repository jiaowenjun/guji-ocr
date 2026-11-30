import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.eval.export_ids_generation_preview import digest, publish, verified_records
from tools.train.finish_ids_generation_126 import RUN_NAMES, select_by_validation, finish, sha256


class GenerationDeliveryTests(unittest.TestCase):
    def test_selection_uses_only_validation_and_stable_tie_break(self):
        candidates = [{'run_name': name, 'validation': {'groups': {'known_leaves': {'top1': .8, 'token_edit': .1}}},
                       'test': {'top1': 1 if index else 0}} for index, name in enumerate(RUN_NAMES)]
        self.assertEqual(select_by_validation(candidates), RUN_NAMES[0])
        candidates[1]['validation']['groups']['known_leaves']['token_edit'] = .09
        self.assertEqual(select_by_validation(candidates), RUN_NAMES[1])
        candidates[0]['validation']['groups']['known_leaves']['top1'] = .81
        self.assertEqual(select_by_validation(candidates), RUN_NAMES[0])

    def test_finish_freezes_selection_before_test_and_checks_prediction_inventory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / 'comparison'
            (root / 'logs').mkdir()
            data = root / 'data/ids-font-planef-v1'
            data.mkdir(parents=True)
            source = {'sample_id': 'fontf-UF0001', 'codepoint': 'U+F0001',
                      'image_sha256': 'image', 'font_sha256': 'font'}
            (data / 'targets-planef.jsonl').write_text(json.dumps(source) + '\n')
            for i, name in enumerate(RUN_NAMES):
                run = root / 'runs' / name
                run.mkdir(parents=True)
                (run / 'status.json').write_text(json.dumps({'state': 'completed'}))
                (root / 'logs' / f'{name}.exitcode').write_text('0')
                (run / 'best.pt').write_bytes(name.encode())
                (run / 'ids_generation.py').write_text('fixture')
                (run / 'dataset-identity.json').write_text(json.dumps({'identity': 'same'}))
                (run / 'config.json').write_text('{}')
                (run / 'best-metrics.json').write_text(json.dumps({'epoch': 1,
                    'validation': {'groups': {'known_leaves': {'top1': .8 + i * .01, 'token_edit': .1}}}}))
            launches = []
            def fake_launch(command, **kwargs):
                self.assertTrue((output / 'selection.json').is_file())
                selection = json.loads((output / 'selection.json').read_text())
                self.assertEqual(selection['selected_run'], RUN_NAMES[1])
                split = command[command.index('--split') + 1]
                path = Path(command[command.index('--output') + 1])
                checkpoint = Path(command[command.index('--checkpoint') + 1])
                path.mkdir()
                launches.append((checkpoint.parent.name, split))
                result = {'checkpoint_sha256': sha256(checkpoint), 'samples': 1}
                (path / 'result.json').write_text(json.dumps(result))
                if split == 'planef':
                    (path / 'predictions.jsonl').write_text(json.dumps(source) + '\n')
                class Process:
                    pid = 123
                    def wait(self): return 0
                return Process()
            with patch('tools.train.finish_ids_generation_126.subprocess.Popen', side_effect=fake_launch), \
                 patch('tools.train.finish_ids_generation_126.subprocess.check_output', return_value='7'):
                finish(root, output, Path('/python'), 1)
            status = json.loads((output / 'status.json').read_text())
            self.assertEqual(status['state'], 'completed')
            self.assertEqual(status['planef_samples'], 1)
            self.assertEqual(launches, [(RUN_NAMES[0], 'test'), (RUN_NAMES[1], 'test'), (RUN_NAMES[1], 'planef')])

    def test_export_validates_metrics_completeness_and_images(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image = root / 'glyph.png'
            image.write_bytes(b'fixture image bytes')
            source = {'sample_id': 'font0-U4E00', 'codepoint': 'U+4E00', 'image': 'glyph.png',
                      'image_sha256': digest(image), 'target_ids': ['⿰木日']}
            prediction = {**source, 'references': ['⿰木日'],
                          'candidates': [{'ids': '⿰木日', 'rank_score': -.1, 'log_probability': -.2}],
                          'metrics': {'top1': True, 'top5': True, 'known': True}}
            metrics = {'samples': 1, 'top1': 1, 'top5': 1}
            result = verified_records([prediction], [source], metrics, root)
            self.assertTrue(result[0]['hit_top1'])
            with self.assertRaisesRegex(ValueError, 'Duplicate'):
                verified_records([prediction, prediction], [source], metrics, root)
            with self.assertRaisesRegex(ValueError, 'Missing'):
                verified_records([], [source], metrics, root)
            with self.assertRaisesRegex(ValueError, 'Metrics mismatch'):
                verified_records([prediction], [source], {**metrics, 'top1': 0}, root)
            image.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'Image hash'):
                verified_records([prediction], [source], metrics, root)

    def test_equivalence_fields_are_parallel_to_strict_hits(self):
        from tools.eval.export_ids_generation_preview import equivalence_summary
        fallback = {'𠈇': '⿰亻㐁'}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'glyph.png').write_bytes(b'fixture')
            source = {'sample_id': 'font0-U375B', 'codepoint': 'U+375B', 'image': 'glyph.png',
                      'image_sha256': digest(root / 'glyph.png'), 'target_ids': ['⿱宀𠈇']}
            ids = ['⿱日西', '⿱宀陋', '⿱宀因', '⿱宀⿰亻㐁', '⿱宀低']
            prediction = {**source, 'references': ['⿱宀𠈇'],
                          'candidates': [{'ids': x, 'rank_score': -.1 * i, 'log_probability': -.2 * i}
                                         for i, x in enumerate(ids, 1)],
                          'metrics': {'top1': False, 'top5': False, 'known': True}}
            metrics = {'samples': 1, 'top1': 0, 'top5': 0}
            result = verified_records([prediction], [source], metrics, root, fallback)[0]
            # Strict fields keep their meaning and still agree with the training metrics.
            self.assertIs(result['hit_top1'], False)
            self.assertIs(result['hit_top5'], False)
            self.assertIs(result['hit_top1_equiv'], False)
            self.assertIs(result['hit_top5_equiv'], True)
            self.assertEqual(result['equiv_rank'], 4)
            summary = equivalence_summary([result])
            self.assertEqual((summary['samples'], summary['top1'], summary['top5']), (1, 0.0, 1.0))
            # Without a fallback map the equivalence fields stay empty rather than guessing.
            plain = verified_records([prediction], [source], metrics, root)[0]
            self.assertIsNone(plain['hit_top1_equiv'])
            self.assertIsNone(plain['hit_top5_equiv'])
            self.assertIsNone(plain['equiv_rank'])
            self.assertIsNone(equivalence_summary([plain]))

    def test_equivalence_never_loses_a_strict_hit_in_export(self):
        fallback = {'𠈇': '⿰亻㐁'}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'glyph.png').write_bytes(b'fixture')
            source = {'sample_id': 'font0-U4E00', 'codepoint': 'U+4E00', 'image': 'glyph.png',
                      'image_sha256': digest(root / 'glyph.png'), 'target_ids': ['⿰木日']}
            prediction = {**source, 'references': ['⿰木日'],
                          'candidates': [{'ids': '⿰木日', 'rank_score': -.1, 'log_probability': -.2}],
                          'metrics': {'top1': True, 'top5': True, 'known': True}}
            result = verified_records([prediction], [source], {'samples': 1, 'top1': 1, 'top5': 1},
                                      root, fallback)[0]
            self.assertTrue(result['hit_top1'] and result['hit_top1_equiv'])
            self.assertEqual(result['equiv_rank'], 1)

    def test_planef_equivalence_fields_stay_empty(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'glyph.png').write_bytes(b'fixture')
            source = {'sample_id': 'fontf-UF0001', 'codepoint': 'U+F0001', 'image': 'glyph.png',
                      'image_sha256': digest(root / 'glyph.png'), 'font_sha256': 'font', 'target_ids': []}
            prediction = {**source, 'candidates': [{'ids': '⿰木日', 'rank_score': -.1, 'log_probability': -.2}]}
            result = verified_records([prediction], [source], None, root, {'日': '⿱一口'})[0]
            self.assertIsNone(result['hit_top1_equiv'])
            self.assertIsNone(result['hit_top5_equiv'])
            self.assertIsNone(result['equiv_rank'])

    def test_failed_publish_keeps_existing_manifest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data, public, run = [root / name for name in ('data', 'public', 'run')]
            for directory in (data, public, run):
                directory.mkdir()
            (data / 'validation.jsonl').write_text('')
            manifest = {'summary': {'prediction_samples': 42}, 'tables': {
                'validation.jsonl': {'sha256': digest(data / 'validation.jsonl')}}}
            (data / 'manifest.json').write_text(json.dumps(manifest))
            (run / 'dataset-identity.json').write_text(json.dumps({'manifest_sha256': digest(data / 'manifest.json')}))
            (run / 'config.json').write_text(json.dumps({'backbone': 'resnet34'}))
            (run / 'best-metrics.json').write_text(json.dumps({'epoch': 1, 'validation': {'groups': {'all': {}}}}))
            (run / 'status.json').write_text(json.dumps({'state': 'training', 'epoch': 2}))
            (run / 'validation-best.jsonl').write_text('')
            (public / 'manifest.json').write_text('previous valid manifest')
            with patch('tools.eval.export_ids_generation_preview.verified_records', side_effect=ValueError('bad data')):
                with self.assertRaisesRegex(ValueError, 'bad data'):
                    publish(data, [run], None, public, 'new-version')
            self.assertEqual((public / 'manifest.json').read_text(), 'previous valid manifest')
            self.assertFalse((public / 'versions/new-version').exists())

    def test_planef_has_no_accuracy_even_when_candidate_matches_other_reference(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'glyph.png').write_bytes(b'fixture')
            source = {'sample_id': 'fontf-UF0001', 'codepoint': 'U+F0001', 'image': 'glyph.png',
                      'image_sha256': digest(root / 'glyph.png'), 'font_sha256': 'font', 'target_ids': []}
            prediction = {**source, 'candidates': [{'ids': '⿰木日', 'rank_score': -.1, 'log_probability': -.2}]}
            result = verified_records([prediction], [source], None, root)[0]
            self.assertIsNone(result['hit_top1'])
            self.assertIsNone(result['hit_top5'])
            self.assertEqual(result['status'], 'proposed_unverified')


if __name__ == '__main__':
    unittest.main()
