"""Check meaningful evaluation failures and source-group leakage safeguards."""
import copy
import importlib.util
from pathlib import Path
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


evaluation = load('frame_evaluation', 'tools/eval/eval_frame_pilot.py')
builder = load('frame_builder', 'tools/train/frame_pilot.py')


class FramePilotTests(unittest.TestCase):
    def setUp(self):
        self.quad = np.array([[20., 10.], [80., 10.], [80., 90.], [20., 90.]])
        self.row = {'body_quad': self.quad.tolist(), 'width': 100,
                    'height': 100, 'spine_side': 'left'}

    def test_exact_match(self):
        result = evaluation.geometry(self.quad, self.row)
        self.assertEqual(result['corner_mean_px'], 0)
        self.assertEqual(result['iou'], 1)
        self.assertEqual(result['visible_spine_residual_fraction'], 0)
        self.assertTrue(result['pass4'])

    def test_outward_separator_leaks_spine_without_removing_body(self):
        for side, points, delta in [('left', [0, 3], -5), ('right', [1, 2], 5)]:
            with self.subTest(side=side):
                shifted = self.quad.copy()
                shifted[points, 0] += delta
                result = evaluation.geometry(shifted, {**self.row, 'spine_side': side})
                self.assertGreater(result['visible_spine_residual_fraction'], .2)
                self.assertEqual(result['body_removed_fraction'], 0)
                self.assertFalse(result['pass4'])
                self.assertTrue(result['pass8'])

    def test_inward_separator_removes_blank_body_too(self):
        shifted = self.quad.copy()
        shifted[[0, 3], 0] += 5
        result = evaluation.geometry(shifted, self.row)
        self.assertGreater(result['body_removed_fraction'], .05)
        self.assertEqual(result['visible_spine_residual_fraction'], 0)

    def test_missing_and_reversed_points_fail(self):
        for quad in [None, self.quad[::-1], np.zeros((4, 2))]:
            self.assertFalse(evaluation.geometry(quad, self.row)['valid'])

    def test_missing_page_penalizes_selection(self):
        result = evaluation.summarize([
            {'gt_body': True, 'geometry': evaluation.geometry(None, self.row),
             'image_diagonal': 100., 'pred_quad': None},
            {'gt_body': True, 'geometry': evaluation.geometry(self.quad, self.row),
             'image_diagonal': 100., 'pred_quad': self.quad.tolist()}])
        self.assertEqual(result['selection_score_px'], 50.)
        self.assertEqual(result['miss_or_invalid'], 1)

    def test_frozen_annotations_valid(self):
        builder.validate(builder.records())

    def test_same_group_cannot_cross_splits(self):
        rows = copy.deepcopy(builder.records()[:2])
        rows[1]['source_group'] = rows[0]['source_group']
        rows[1]['split'] = 'val' if rows[0]['split'] == 'train' else 'train'
        with self.assertRaisesRegex(AssertionError, 'split leakage'):
            builder.validate(rows)

    def test_duplicate_image_cannot_cross_splits(self):
        rows = copy.deepcopy(builder.records()[:2])
        rows[1]['image_sha256'] = rows[0]['image_sha256']
        rows[1]['split'] = 'val' if rows[0]['split'] == 'train' else 'train'
        with self.assertRaisesRegex(AssertionError, 'split leakage'):
            builder.validate(rows)


if __name__ == '__main__':
    unittest.main()
