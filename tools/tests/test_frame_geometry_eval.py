"""Reviewed geometry must retain evidence, split identity, and unresolved coverage."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT/'datasets/kangxi-gold/frame-geometry-eval-v1'
ORIGINAL = ROOT/'datasets/kangxi-gold/frame-full-v1/annotations.json'
sys.path.insert(0, str(ROOT/'tools/dataset'))
sys.path.insert(0, str(ROOT/'tools/eval'))
from finalize_frame_geometry import freeze, validate_decisions
from eval_frame_geometry import load_reviewed_dataset, score, validate_manifest


def read(path):
    return json.loads(path.read_text())


class FrameGeometryFreezeTests(unittest.TestCase):
    def setUp(self):
        self.primary = read(BASE/'evidence/blind/audit.json')
        self.assisted = read(BASE/'evidence/assisted/audit.json')
        self.decisions = read(BASE/'review-decisions.json')

    def test_missing_or_duplicate_review_cannot_be_frozen(self):
        duplicate = copy.deepcopy(self.decisions)
        duplicate['groups'].append(duplicate['groups'][0])
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            validate_decisions(self.primary, self.assisted, duplicate)
        missing = copy.deepcopy(self.decisions)
        missing['groups'][0]['pages'].pop()
        with self.assertRaisesRegex(ValueError, 'full fixed audit scope'):
            validate_decisions(self.primary, self.assisted, missing)

    def test_assisted_or_flagged_geometry_cannot_be_core(self):
        for source in ('assisted', 'blind'):
            decisions = copy.deepcopy(self.decisions)
            group = next(g for g in decisions['groups'] if g['source']==source and g['tier']=='challenge')
            group['tier'] = 'core'
            with self.assertRaisesRegex(ValueError, 'Core requires independent stable'):
                validate_decisions(self.primary, self.assisted, decisions)

    def test_threshold_instability_cannot_be_accepted(self):
        group = next(g for g in self.decisions['groups'] if 483 in g['pages'])
        group['tier'] = 'challenge'
        with self.assertRaisesRegex(ValueError, 'Unstable geometry'):
            validate_decisions(self.primary, self.assisted, self.decisions)

    def test_unresolved_coordinates_are_not_published_as_reference(self):
        dataset = freeze(self.primary, self.assisted, self.decisions)
        pending = [r for r in dataset['pages'] if r['tier']=='pending']
        self.assertEqual(len(pending), 8)
        self.assertTrue(all(r['body_quad'] is None for r in pending))
        self.assertTrue(any('candidate_quad' in r for r in pending))
        self.assertTrue(all(not r['training_allowed'] for r in dataset['pages']))


class FrameGeometryEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.dataset = read(BASE/'annotations.json')
        self.original = read(ORIGINAL)

    def test_packaged_review_is_complete_and_reproducible(self):
        dataset = load_reviewed_dataset(BASE/'annotations.json', ORIGINAL)
        self.assertEqual(dataset['counts'], {'core':28, 'challenge':36, 'pending':8})
        self.assertEqual(len(dataset['evidence_files']), 32)
        # Frozen source snapshots retain the exact measurement code, even when current tools move or evolve.
        primary = read(BASE/'evidence/blind/audit.json')
        assisted = read(BASE/'evidence/assisted/audit.json')
        for path, expected in (
            (BASE/'evidence/source/audit_frame_geometry.py', primary['auditor_sha256']),
            (BASE/'evidence/source/assist_frame_geometry.py', assisted['script_sha256']),
            (BASE/'evidence/source/finalize_frame_geometry.py', dataset['provenance']['finalizer_sha256']),
        ):
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), expected)

    def test_source_identity_split_or_scope_cannot_change(self):
        for key,value in (('split','train'), ('image','wrong.jpg'), ('source_group','another-group')):
            dataset = copy.deepcopy(self.dataset)
            dataset['pages'][0][key] = value
            with self.assertRaisesRegex(ValueError, 'source identity or split'):
                validate_manifest(dataset, self.original)
        for rows in (self.dataset['pages'][:-1], self.dataset['pages']+[self.dataset['pages'][0]]):
            with self.assertRaisesRegex(ValueError, 'held-out scope'):
                validate_manifest({**self.dataset,'pages':rows}, self.original)

    def test_pending_is_unscored_and_missing_prediction_is_penalized(self):
        accepted = next(r for r in self.dataset['pages'] if r['tier']=='core')
        pending = next(r for r in self.dataset['pages'] if r['tier']=='pending')
        missing = score([accepted,pending], [])
        group = missing['summaries']['core'][accepted['split']]
        self.assertEqual((group['body_pages'],group['miss_or_invalid'],group['negative_pages']), (1,1,0))
        self.assertEqual(group['pass8_pages'], 0)
        self.assertAlmostEqual(group['missing_penalized_corner_mean_px'], np.hypot(accepted['width'],accepted['height']))
        self.assertEqual(len(missing['unscored_pages']), 1)
        self.assertEqual(missing['coverage']['scope'], 2)
        prediction = [{'page':accepted['page'],'pred_quad':accepted['body_quad']}]
        correct = score([accepted,pending], prediction)
        group = correct['summaries']['core'][accepted['split']]
        self.assertEqual((group['pass4_pages'],group['corner_mean_px']), (1,0))
        self.assertIsNone(correct['summaries']['challenge']['test']['corner_mean_px'])
        json.dumps(correct, allow_nan=False)

    def test_duplicate_or_mismatched_predictions_rejected(self):
        row = self.dataset['pages'][0]
        prediction = {'page':row['page'],'pred_quad':row['body_quad']}
        with self.assertRaisesRegex(ValueError, 'Duplicate prediction'):
            score([row], [prediction,prediction])
        for key,value in (('split','train'), ('image_sha256','wrong')):
            with self.assertRaisesRegex(ValueError, 'Prediction source identity'):
                score([row], [{**prediction,key:value}])

    def test_stale_visual_review_and_altered_coordinates_rejected(self):
        # No images are copied: these corruptions must be caught before rendering
        # evidence is read. This also works when the raw-image drive is offline.
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            paths = ['annotations.json','review-decisions.json','spine-review.json',
                     'evidence/blind/audit.json','evidence/assisted/audit.json']
            for relative in paths:
                target = base/relative
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(BASE/relative,target)
            review = read(base/'spine-review.json')
            review['reviewed_pages'].pop()
            (base/'spine-review.json').write_text(json.dumps(review))
            with self.assertRaisesRegex(ValueError, 'Incomplete separator review'):
                load_reviewed_dataset(base/'annotations.json', ORIGINAL)
            dataset = read(base/'annotations.json')
            dataset['pages'][0]['body_quad'][0][0] += 1
            (base/'annotations.json').write_text(json.dumps(dataset))
            with self.assertRaisesRegex(ValueError, 'Coordinates differ from reviewed evidence'):
                load_reviewed_dataset(base/'annotations.json', ORIGINAL)


if __name__=='__main__':
    unittest.main()
