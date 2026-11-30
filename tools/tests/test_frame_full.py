"""Scope, exclusion, split leakage and corner-loss safeguards for full training."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/dataset'))
from build_frame_dataset import allowed_pages
from export_frame_dataset import validate


class FrameFullDatasetTests(unittest.TestCase):
    def setUp(self):
        base = ROOT/'datasets/kangxi-gold/frame-full-v1'
        self.source = json.loads((base/'source-manifest.json').read_text())['pages']
        data = json.loads((base/'annotations.json').read_text())
        self.rows, self.excluded = data['pages'], data['excluded']

    def test_frozen_scope_and_exclusions(self):
        validate(self.rows, self.excluded, self.source)
        self.assertEqual((len(self.source), len(self.rows), len(self.excluded)), (982, 867, 115))
        included = {r['page'] for r in self.rows}
        # Framed blank pages and title covers must be removed; sparse body retained.
        for page in (329, 337, 390, 398, 556, 615, 621, 627, 765, 997, 1154):
            self.assertNotIn(page, included)
        for page in (383, 557, 558, 578, 626, 699, 715, 764, 857, 859):
            self.assertIn(page, included)
        self.assertNotIn(808, included)  # Pilot page is draft in the authorized snapshot.

    def test_scope_cannot_silently_drop_or_duplicate_pages(self):
        for rows in (self.rows[:-1], self.rows+[self.rows[0]]):
            with self.assertRaisesRegex(ValueError, 'partition'):
                validate(rows, self.excluded, self.source)

    def test_reintroduced_blank_page_rejected(self):
        row = copy.deepcopy(self.rows[0])
        row['page_type'] = 'blank'
        with self.assertRaisesRegex(ValueError, 'Excluded page type'):
            validate([row]+self.rows[1:], self.excluded, self.source)

    def test_adjacent_source_group_cannot_cross_splits(self):
        rows = copy.deepcopy(self.rows)
        rows[1]['split'] = 'test'
        with self.assertRaisesRegex(ValueError, 'Split leakage'):
            validate(rows, self.excluded, self.source)

    def test_unreviewed_holdout_or_flagged_candidate_rejected(self):
        for predicate in (lambda r:r['split']=='test', lambda r:bool(r['proposal_issues'])):
            rows = copy.deepcopy(self.rows)
            row = next(r for r in rows if predicate(r))
            row['review_status'] = 'machine_proposed'
            with self.assertRaisesRegex(ValueError, 'requires? visual review'):
                validate(rows, self.excluded, self.source)

    def test_draft_or_unsafe_source_path_rejected(self):
        for change in ({'status': 'draft'}, {'image': '../0312.jpg'}):
            rows = copy.deepcopy(self.source)
            rows[0].update(change)
            with tempfile.TemporaryDirectory() as d:
                path = Path(d)/'source.json'
                path.write_text(json.dumps({'expected_count': 982, 'pages': rows}))
                with self.assertRaises(ValueError):
                    allowed_pages(path, 982)

    def test_far_corner_keeps_gradient_and_hidden_corner_has_none(self):
        import torch
        spec = importlib.util.spec_from_file_location('frame_train', ROOT/'tools/train/train_frame.py')
        train = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(train)
        pred = torch.full((2, 4, 3), 1000., requires_grad=True)
        target = torch.zeros((2, 4, 3))
        mask = torch.tensor([[True, True, True, False], [True, True, True, False]])
        loss = train.frame_keypoint_forward(None, pred, target, mask, torch.tensor([[100.], [10000.]]))
        loss.backward()
        self.assertTrue(torch.isfinite(loss))
        self.assertTrue((pred.grad[:, :3, :2] > 0).all())
        self.assertTrue((pred.grad[:, 3, :] == 0).all())
        self.assertTrue((pred.grad[:, :, 2] == 0).all())


if __name__ == '__main__':
    unittest.main()
