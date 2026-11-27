"""Provider isolation, explicit fallback, hot replacement and comparison semantics."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'dataset'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'eval'))
import body_frame as bf
import scan_grid as sg
from compare_frame_pipeline import compare, summarize

QUAD = [[60., 160.], [1020., 170.], [1020., 1590.], [60., 1570.]]


class BodyFrameTests(unittest.TestCase):
    def setUp(self):
        registry = dict(bf._PROVIDERS)
        self.addCleanup(lambda: (bf._PROVIDERS.clear(), bf._PROVIDERS.update(registry)))
        self.context = bf.FrameContext(np.full((1680, 1130), 240, np.uint8))
        self.calls = []
        self.version = 1
        def detector(context, spec):
            self.calls.append(spec['type'])
            return bf.BodyFrame(copy.deepcopy(QUAD), spec['type'], 'test')
        bf.register_provider('test-frame', detector, fingerprint=lambda spec: self.version,
                             normalize=lambda options: options)

    def test_registered_provider_can_be_replaced_without_downstream_changes(self):
        first = bf.detect_frame(self.context, 'test-frame')
        digest = bf.fingerprint('test-frame')
        self.version = 2
        self.assertNotEqual(digest, bf.fingerprint('test-frame'))
        self.assertEqual(first.quad, QUAD)
        def replacement(context, spec):
            return bf.BodyFrame([[x+2, y] for x, y in QUAD], 'test-frame', 'test-v2')
        bf.register_provider('test-frame', replacement, fingerprint=lambda spec: 3, normalize=lambda options: options)
        self.assertEqual(bf.detect_frame(self.context, 'test-frame').quad[0], [62, 160])

    def test_invalid_or_unavailable_frame_falls_back_only_when_requested(self):
        def invalid(context, spec):
            return bf.BodyFrame(QUAD[::-1], 'broken', 'test')
        bf.register_provider('broken', invalid, fingerprint=lambda spec: 1, normalize=lambda options: options)
        with self.assertRaises(bf.FrameUnavailable):
            bf.detect_frame(self.context, 'broken')
        result = bf.detect_frame(self.context, {'type': 'fallback', 'providers': ['broken', 'test-frame']})
        self.assertEqual(result.provider, 'test-frame')
        self.assertTrue(result.diagnostics['fallback_used'])
        self.assertIn('convex', result.diagnostics['attempts'][0]['error'])
        self.assertEqual(self.calls, ['test-frame'])
        nested = bf.detect_frame(self.context, {'type': 'fallback', 'providers': [
            {'type': 'fallback', 'providers': ['broken', 'test-frame']}, 'test-frame']})
        self.assertTrue(nested.diagnostics['fallback_used'])

    def test_configuration_errors_do_not_silently_fall_back(self):
        for spec in ('unknown', {'type': 'yolo', 'weights': '/tmp/untrusted.pt'},
                     {'type': 'yolo', 'device': 'arbitrary'}, {'type': 'yolo', 'imgsz': 0},
                     {'type': 'yolo', 'min_confidence': float('nan')},
                     {'type': 'fallback', 'providers': ['unknown', 'rules']}):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                bf.normalize_spec(spec)

    def test_geometric_guard_rejects_crossings_nan_and_outside_coordinates(self):
        for quad in (QUAD[::-1], [[float('nan'), 0]]*4, [[x-1000, y] for x, y in QUAD],
                     [[1, 1], [2, 1], [2, 2], [1, 2]]):
            with self.assertRaises(bf.FrameUnavailable):
                bf.validate_quad(quad, self.context.gray.shape)

    def test_missing_model_never_triggers_a_download_and_weight_bytes_invalidate(self):
        with tempfile.TemporaryDirectory() as d:
            weights = Path(d)/'model.pt'
            with patch.dict('os.environ', {'GUJI_FRAME_WEIGHTS': str(weights)}), patch.object(bf, '_load_model') as load:
                absent = bf.fingerprint('yolo')
                with self.assertRaises(bf.FrameUnavailable):
                    bf.detect_frame(self.context, 'yolo')
                load.assert_not_called()
                weights.write_bytes(b'first')
                one = bf.fingerprint('yolo')
                weights.write_bytes(b'other')  # same path and length
                two = bf.fingerprint('yolo')
                self.assertEqual(len({absent, one, two}), 3)

    def test_yolo_adapter_does_not_rerun_rule_frame_search_and_retains_sparse_slots(self):
        frame = bf.detect_frame(self.context, 'test-frame')
        with patch('ocr_scan.detect_grid', side_effect=AssertionError('Unexpected rule localization')), \
             patch.object(sg.segmentation, '_fit_for_block', return_value=None):
            boxes = sg.band_boxes(self.context.gray, 1130, 1680, prepared=frame)
        self.assertEqual(len(boxes), 8)
        self.assertEqual(boxes[-1][0], 60)
        self.assertEqual(boxes[0][2], 1020)
        self.assertGreater(boxes[0][1], boxes[-1][1])
        self.assertGreater(boxes[0][3]-boxes[-1][3], boxes[0][1]-boxes[-1][1])

    def test_strategy_cache_isolated_hot_replacement_and_degraded_results_not_pinned(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); image = root/'scan.png'; cache = root/'cache'
            Image.fromarray(self.context.gray).save(image)
            request = {'page': 578, 'frame': 'test-frame'}
            with patch.object(sg.segmentation, '_fit_for_block', return_value=None):
                a = sg.scan_grid(request, image=image, cache=cache)
                b = sg.scan_grid(request, image=image, cache=cache)
                self.assertEqual(a, b)
                self.assertEqual(len(self.calls), 1)
                self.version += 1
                sg.scan_grid(request, image=image, cache=cache)
                self.assertEqual(len(self.calls), 2)
                self.assertEqual(len(list(cache.rglob('0578.json'))), 2)
                def missing(context, spec):
                    raise bf.FrameUnavailable('temporary device failure')
                bf.register_provider('missing', missing, fingerprint=lambda spec: 1, normalize=lambda options: options)
                fallback = {'page': 578, 'frame': {'type': 'fallback', 'providers': ['missing', 'test-frame']}}
                for _ in range(2):
                    result = sg.scan_grid(fallback, image=image, cache=cache)
                    self.assertTrue(result['frame']['diagnostics']['fallback_used'])
                self.assertEqual(len(self.calls), 4)
                self.assertEqual(len(list(cache.rglob('0578.json'))), 2)

    def test_frame_only_does_not_run_cells_or_mutate_transcription(self):
        with tempfile.TemporaryDirectory() as d:
            image = Path(d)/'scan.png'; Image.fromarray(self.context.gray).save(image)
            with patch.object(sg, 'band_boxes', side_effect=AssertionError('Unexpected downstream work')):
                result = sg.scan_frame({'page': 578, 'frame': 'test-frame'}, image=image)
            self.assertEqual(result['frame']['quad'], QUAD)
            self.assertNotIn('blank_cells', result)
            with self.assertRaises(ValueError):
                sg.scan_grid({'page': 578}, image=image, cache=Path(d), frame_result=bf.detect_frame(self.context, 'test-frame'))


class PipelineComparisonTests(unittest.TestCase):
    def test_same_counts_do_not_hide_changed_blank_or_large_slots_and_ring_assignment(self):
        a = {'bands': [[60+120*i, 160, 180+120*i, 1600] for i in range(8)],
             'blank_cells': [{'band': 0, 'col': 0, 'row': 1}], 'large_rows': [[0, 1]]+[[]]*7,
             'centered_rows': [[]]*8, 'rings': [{'band': 0, 'row': 1, 'x': 120, 'y': 220, 'r': 45, 'label': None}]}
        b = copy.deepcopy(a)
        b['blank_cells'][0]['row'] = 2
        b['large_rows'][0] = [2, 3]
        b['rings'][0].update(band=1, label='二')
        c = compare(a, b)
        self.assertFalse(c['blanks']['exact'])
        self.assertEqual(c['blanks']['intersection'], 0)
        self.assertFalse(c['large_rows']['exact'])
        self.assertEqual(len(c['rings']['matched']), 1)
        self.assertFalse(c['rings']['matched'][0]['same_slot'])
        self.assertFalse(c['rings']['matched'][0]['same_label'])
        self.assertEqual(max(c['grid']['corner_max_per_cell_px']), 0)
        summary = summarize([{'page': 1, 'rules_ok': True, 'yolo_ok': True, 'comparison': c},
                             {'page': 2, 'rules_ok': False, 'yolo_ok': True}])
        self.assertEqual(summary['paired_success'], 1)
        self.assertEqual(summary['rules_failures'], [2])
        self.assertEqual(summary['blanks']['changed_slots'], 2)


if __name__ == '__main__':
    unittest.main()
